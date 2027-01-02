import ipaddress
import socket

import pytest

from crawler.http import fetch_once, fetch_with_redirects
from crawler.ip_policy import IpPolicyError, is_blocked_ip, resolve_public_ips
from crawler.url_policy import UrlPolicyError, normalize_public_url
from tests.mock_http import MockStand


PUBLIC_PIN = "8.8.8.8"


def public_resolver(host, port):
    return [PUBLIC_PIN]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.8/",
        "http://192.168.0.10/",
        "https://metadata.google.internal/",
    ],
)
def test_literal_and_local_urls_blocked(url):
    with pytest.raises(UrlPolicyError):
        normalize_public_url(url)
    result = fetch_once(url)
    assert result.status == "blocked"


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.9.9",
        "192.168.1.20",
        "169.254.169.254",
        "100.100.100.200",
        "::1",
        "fc00::1",
        "fe80::1",
        "fd00:ec2::254",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
    ],
)
def test_blocked_ip_matrix(ip):
    assert is_blocked_ip(ipaddress.ip_address(ip))


def test_dns_rebinding_private_resolution(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.9", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(IpPolicyError):
        resolve_public_ips("evil.example", 80)
    result = fetch_once("http://evil.example/")
    assert result.status == "blocked"


def test_dns_ipv6_ula_blocked(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("fd12:3456:789a::1", port, 0, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(IpPolicyError):
        resolve_public_ips("ula.example", 80)


def test_mock_stand_ok_and_chunked_limit():
    stand = MockStand(
        {
            "/ok": {"status": 200, "body": b"<html>ok</html>", "content_type": "text/html"},
            "/big": {"status": 200, "body": b"x" * 5000, "chunked": True, "chunk_size": 256},
        }
    ).start()
    try:
        ok = fetch_once(
            "http://mock.example/ok",
            resolver=public_resolver,
            connector=stand.connector,
            verify_peer=False,
        )
        assert ok.http_status == 200
        assert b"ok" in ok.body
        too_big = fetch_once(
            "http://mock.example/big",
            resolver=public_resolver,
            connector=stand.connector,
            verify_peer=False,
            max_bytes=1000,
        )
        assert too_big.status == "too_large"
        assert too_big.body == b""
    finally:
        stand.stop()


def test_redirect_to_loopback_blocked_on_stand():
    stand = MockStand(
        {
            "/start": {
                "status": 302,
                "body": b"",
                "headers": {"Location": "http://127.0.0.1/secret"},
            }
        }
    ).start()
    try:
        result = fetch_with_redirects(
            "http://mock.example/start",
            resolver=public_resolver,
            connector=stand.connector,
            verify_peer=False,
        )
        assert result.status == "blocked"
    finally:
        stand.stop()


def test_redirect_to_metadata_host_blocked():
    stand = MockStand(
        {
            "/start": {
                "status": 302,
                "body": b"",
                "headers": {"Location": "http://169.254.169.254/latest/meta-data/"},
            }
        }
    ).start()
    try:
        result = fetch_with_redirects(
            "http://mock.example/start",
            resolver=public_resolver,
            connector=stand.connector,
            verify_peer=False,
        )
        assert result.status == "blocked"
    finally:
        stand.stop()


def test_peer_mismatch_blocked():
    stand = MockStand({"/ok": {"status": 200, "body": b"ok"}}).start()
    try:
        result = fetch_once(
            "http://mock.example/ok",
            resolver=public_resolver,
            connector=stand.connector,
            verify_peer=True,
        )
        assert result.status == "blocked"
        assert result.error == "peer_mismatch"
    finally:
        stand.stop()
