"""Нормализация публичного URL и запрет служебных имён."""

from __future__ import annotations

import re
from urllib.parse import quote, unquote, urlsplit, urlunsplit

BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".home",
    ".lan",
    ".arpa",
    ".invalid",
    ".onion",
)
HOST_RE = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,61}"
)


class UrlPolicyError(ValueError):
    pass


def normalize_public_url(raw: str) -> tuple[str, str]:
    if not isinstance(raw, str) or not 1 <= len(raw.strip()) <= 1200:
        raise UrlPolicyError("Некорректная длина URL")
    s = raw.strip()
    if re.search(r"[\s\\\x00-\x1f]", s):
        raise UrlPolicyError("URL содержит пробелы или управляющие символы")
    parts = urlsplit(s if "://" in s else "https://" + s)
    if parts.scheme not in ("http", "https"):
        raise UrlPolicyError("Разрешены только http и https")
    if parts.username is not None or parts.password is not None:
        raise UrlPolicyError("Учётные данные в URL запрещены")
    host = (parts.hostname or "").encode("idna").decode().lower().rstrip(".")
    if not host or len(host) > 253:
        raise UrlPolicyError("Некорректное имя хоста")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(BLOCKED_SUFFIXES):
        raise UrlPolicyError("Служебное имя хоста запрещено")
    if not HOST_RE.fullmatch(host):
        raise UrlPolicyError("Имя хоста не похоже на публичный домен")
    port = parts.port
    if port not in (None, 80, 443):
        raise UrlPolicyError("Разрешены только порты 80 и 443")
    if parts.scheme == "http" and port not in (None, 80):
        raise UrlPolicyError("Для HTTP допустим только порт 80")
    if parts.scheme == "https" and port not in (None, 443):
        raise UrlPolicyError("Для HTTPS допустим только порт 443")
    path = parts.path or "/"
    if "\\" in path:
        raise UrlPolicyError("Обратный слеш в пути запрещён")
    netloc = host
    url = urlunsplit((parts.scheme, netloc, quote(unquote(path), safe="/-._~"), parts.query, ""))
    domain = host.removeprefix("www.")
    return url, domain


def same_site(url: str, domain: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    host = host.removeprefix("www.")
    return host == domain.removeprefix("www.")
