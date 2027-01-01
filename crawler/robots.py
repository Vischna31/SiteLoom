"""Разбор robots.txt без сетевых побочных эффектов — текст передаёт вызывающий."""

from __future__ import annotations

from urllib.robotparser import RobotFileParser


def allowed(robots_txt: str, url: str, user_agent: str = "SiteAuditBot/1.0") -> bool:
    parser = RobotFileParser()
    parser.parse((robots_txt or "").splitlines())
    try:
        return parser.can_fetch(user_agent, url)
    except Exception:
        return True


def crawl_delay(robots_txt: str, user_agent: str = "SiteAuditBot/1.0") -> float | None:
    parser = RobotFileParser()
    parser.parse((robots_txt or "").splitlines())
    try:
        delay = parser.crawl_delay(user_agent)
    except Exception:
        return None
    if delay is None:
        return None
    return float(delay)
