"""Простые лимиты попыток входа и регистрации."""

from __future__ import annotations

import time

from django.conf import settings
from django.core.cache import cache


def client_ip(request) -> str:
    return request.META.get("REMOTE_ADDR") or "unknown"


def _bucket(key: str, window: int) -> tuple[int, float]:
    now = time.time()
    data = cache.get(key)
    if not data or now - data["start"] >= window:
        return 0, now
    return int(data["count"]), float(data["start"])


def is_limited(key: str, limit: int, window: int) -> bool:
    count, _start = _bucket(key, window)
    return count >= limit


def hit(key: str, window: int) -> int:
    count, start = _bucket(key, window)
    count += 1
    cache.set(key, {"count": count, "start": start}, window)
    return count


def clear(key: str) -> None:
    cache.delete(key)


def login_limited(request, username: str) -> bool:
    window = settings.LOGIN_FAILURE_WINDOW
    ip = client_ip(request)
    user_key = f"login:user:{(username or '').strip().lower()}"
    ip_key = f"login:ip:{ip}"
    return is_limited(user_key, settings.LOGIN_FAILURE_LIMIT, window) or is_limited(
        ip_key, settings.LOGIN_IP_FAILURE_LIMIT, window
    )


def note_login_failure(request, username: str) -> None:
    window = settings.LOGIN_FAILURE_WINDOW
    hit(f"login:user:{(username or '').strip().lower()}", window)
    hit(f"login:ip:{client_ip(request)}", window)


def clear_login_failures(request, username: str) -> None:
    clear(f"login:user:{(username or '').strip().lower()}")


def register_limited(request) -> bool:
    window = settings.REGISTER_WINDOW
    ip = client_ip(request)
    return is_limited(f"register:ip:{ip}", settings.REGISTER_IP_LIMIT, window) or is_limited(
        "register:global", settings.REGISTER_GLOBAL_LIMIT, window
    )


def note_registration(request) -> None:
    window = settings.REGISTER_WINDOW
    hit(f"register:ip:{client_ip(request)}", window)
    hit("register:global", window)
