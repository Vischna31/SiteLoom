"""HTTP(S) загрузка с пиннингом IP, без авторедиректов, с потоковым лимитом."""

from __future__ import annotations

import http.client
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from crawler.ip_policy import IpPolicyError, is_blocked_ip, resolve_public_ips
from crawler.url_policy import UrlPolicyError, normalize_public_url

USER_AGENT = "SiteAuditBot/1.0"
MAX_BYTES = 10_000_000
CONNECT_TIMEOUT = 6
READ_TIMEOUT = 14
MAX_REDIRECTS = 3


@dataclass
class FetchResult:
    status: str
    http_status: int
    content_type: str
    body: bytes
    final_url: str
    redirect_url: str = ""
    error: str = ""
    peer_ip: str = ""


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, pinned_ip: str, port: int = 443, timeout: float = READ_TIMEOUT):
        context = ssl.create_default_context()
        super().__init__(host, port=port, timeout=timeout, context=context)
        self._pinned_ip = pinned_ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        peer = sock.getpeername()[0]
        if peer != self._pinned_ip:
            sock.close()
            raise OSError("peer_mismatch")
        import ipaddress

        if is_blocked_ip(ipaddress.ip_address(peer)):
            sock.close()
            raise OSError("blocked_peer")
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, pinned_ip: str, port: int = 80, timeout: float = READ_TIMEOUT):
        super().__init__(host, port=port, timeout=timeout)
        self._pinned_ip = pinned_ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        peer = sock.getpeername()[0]
        if peer != self._pinned_ip:
            sock.close()
            raise OSError("peer_mismatch")
        import ipaddress

        if is_blocked_ip(ipaddress.ip_address(peer)):
            sock.close()
            raise OSError("blocked_peer")
        self.sock = sock


def _read_limited(resp: http.client.HTTPResponse, limit: int = MAX_BYTES) -> bytes:
    chunks = []
    total = 0
    while True:
        piece = resp.read(64 * 1024)
        if not piece:
            break
        total += len(piece)
        if total > limit:
            raise ValueError("too_large")
        chunks.append(piece)
    return b"".join(chunks)


def fetch_once(
    url: str,
    *,
    resolver=resolve_public_ips,
    connector=None,
    verify_peer: bool = True,
    max_bytes: int = MAX_BYTES,
) -> FetchResult:
    try:
        normalized, _domain = normalize_public_url(url)
    except UrlPolicyError as exc:
        return FetchResult("blocked", 0, "", b"", url, error=str(exc))
    parts = urlsplit(normalized)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        ips = resolver(host, port)
    except IpPolicyError as exc:
        return FetchResult("blocked", 0, "", b"", normalized, error=str(exc))
    pinned = ips[0]
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    conn: http.client.HTTPConnection
    try:
        if connector is not None:
            conn = http.client.HTTPConnection(host, port=port, timeout=READ_TIMEOUT)
            conn.sock = connector(host, port, pinned)
        elif parts.scheme == "https":
            conn = PinnedHTTPSConnection(host, pinned, port=port, timeout=READ_TIMEOUT)
            conn.connect()
        else:
            conn = PinnedHTTPConnection(host, pinned, port=port, timeout=READ_TIMEOUT)
            conn.connect()
        if verify_peer:
            peer = conn.sock.getpeername()[0]
            import ipaddress

            if peer != pinned or is_blocked_ip(ipaddress.ip_address(peer)):
                conn.close()
                return FetchResult("blocked", 0, "", b"", normalized, error="peer_mismatch", peer_ip=peer)
        conn.sock.settimeout(READ_TIMEOUT)
        conn.request(
            "GET",
            path,
            headers={
                "Host": host,
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/pdf,application/xhtml+xml,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv,*/*;q=0.8",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        status = resp.status
        ctype = resp.getheader("Content-Type") or ""
        location = resp.getheader("Location") or ""
        length = resp.getheader("Content-Length")
        if length and length.isdigit() and int(length) > max_bytes:
            conn.close()
            return FetchResult("too_large", status, ctype, b"", normalized, error="too_large", peer_ip=pinned)
        try:
            body = _read_limited(resp, limit=max_bytes)
        except ValueError:
            conn.close()
            return FetchResult("too_large", status, ctype, b"", normalized, error="too_large", peer_ip=pinned)
        conn.close()
        redirect = urljoin(normalized, location) if location else ""
        return FetchResult(str(status), status, ctype, body, normalized, redirect_url=redirect, peer_ip=pinned)
    except Exception as exc:
        return FetchResult("network", 0, "", b"", normalized, error=str(exc)[:160], peer_ip=pinned)


def fetch_with_redirects(
    url: str,
    *,
    resolver=resolve_public_ips,
    max_hops: int = MAX_REDIRECTS,
    connector=None,
    verify_peer: bool = True,
    max_bytes: int = MAX_BYTES,
) -> FetchResult:
    current = url
    last = None
    for _ in range(max_hops + 1):
        last = fetch_once(
            current,
            resolver=resolver,
            connector=connector,
            verify_peer=verify_peer,
            max_bytes=max_bytes,
        )
        if last.http_status in {301, 302, 303, 307, 308} and last.redirect_url:
            try:
                current, _ = normalize_public_url(last.redirect_url)
            except UrlPolicyError as exc:
                return FetchResult("blocked", last.http_status, last.content_type, b"", last.final_url, error=str(exc))
            continue
        return last
    return FetchResult("redirect_limit", last.http_status if last else 0, "", b"", current, error="too_many_redirects")
