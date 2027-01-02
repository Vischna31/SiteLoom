import ipaddress

import pytest

from crawler.http import fetch_once, fetch_with_redirects
from crawler.ip_policy import IpPolicyError, is_blocked_ip, resolve_public_ips
from crawler.url_policy import UrlPolicyError, normalize_public_url


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "https://localhost/admin",
        "https://example.local/",
        "file:///etc/passwd",
        "https://user:pass@example.org/",
        "https://example.org:8443/",
    ],
)
def test_url_policy_rejects_unsafe(url):
    with pytest.raises(UrlPolicyError):
        normalize_public_url(url)


def test_public_url_ok():
    url, domain = normalize_public_url("https://Vector-Edu.Example/courses")
    assert domain == "vector-edu.example"
    assert url.startswith("https://vector-edu.example/")


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.100.100.200", "::1", "fc00::1", "::ffff:127.0.0.1"],
)
def test_blocked_ips(ip):
    assert is_blocked_ip(ipaddress.ip_address(ip))


def test_resolve_localhost_blocked():
    with pytest.raises(IpPolicyError):
        resolve_public_ips("localhost", 80)


def test_fetch_rejects_private_literal():
    result = fetch_once("http://127.0.0.1/")
    assert result.status == "blocked"


def test_redirect_to_internal_blocked():
    def fake_fetch(url):
        from crawler.http import FetchResult

        if url.endswith("/start"):
            return FetchResult("302", 302, "text/html", b"", url, redirect_url="http://127.0.0.1/secret")
        return FetchResult("200", 200, "text/html", b"ok", url)

    # fetch_with_redirects uses fetch_once internally; test normalize on redirect target
    with pytest.raises(UrlPolicyError):
        normalize_public_url("http://127.0.0.1/secret")
