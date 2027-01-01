"""Ограниченный обход одного сайта: лимиты, robots.txt, сохранение байтов вызывающему."""

from __future__ import annotations

import hashlib
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import urljoin, urlsplit

from audit_core.profile_schema import Profile
from crawler.http import USER_AGENT, FetchResult, fetch_with_redirects
from crawler.planner import choose, excluded
from crawler.robots import allowed, crawl_delay
from crawler.url_policy import UrlPolicyError, normalize_public_url, same_site
from parsers.html_parser import parse_html

FetchFn = Callable[[str], FetchResult]


@dataclass
class CrawlLimits:
    max_pages: int = 30
    max_depth: int = 3
    timeout_sec: int = 180
    respect_robots: bool = True
    delay_sec: float = 1.0


@dataclass
class FetchedPage:
    url: str
    body: bytes
    content_type: str
    http_status: int
    sha256: str
    fetched_at: str
    depth: int


@dataclass
class CrawlResult:
    pages: list[FetchedPage] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    skipped_robots: list[str] = field(default_factory=list)
    skipped_external: list[str] = field(default_factory=list)
    limits_hit: list[str] = field(default_factory=list)
    plan_closed: bool = True
    cancelled: bool = False
    last_step: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def crawl_site(
    start_url: str,
    profile: Profile,
    limits: CrawlLimits,
    *,
    fetcher: FetchFn | None = None,
    cancel_flag: Callable[[], bool] | None = None,
    on_progress: Callable[[CrawlResult], None] | None = None,
) -> CrawlResult:
    fetch = fetcher or fetch_with_redirects
    start, domain = normalize_public_url(start_url)
    result = CrawlResult()
    started = time.monotonic()
    robots_txt = ""
    robots_url = f"{urlsplit(start).scheme}://{urlsplit(start).hostname}/robots.txt"
    robots_fetch = fetch(robots_url)
    if robots_fetch.http_status == 200 and robots_fetch.body:
        robots_txt = robots_fetch.body.decode("utf-8", "replace")
    delay = max(limits.delay_sec, crawl_delay(robots_txt) or 0)

    queue: list[tuple[int, int, str]] = [(0, 0, start)]
    labels = {start: "старт"}
    seen = {start}
    visits: Counter = Counter()
    last_request = 0.0

    def progress(step: str):
        result.last_step = step
        if on_progress:
            on_progress(result)

    while queue:
        if cancel_flag and cancel_flag():
            result.cancelled = True
            result.plan_closed = False
            result.limits_hit.append("cancelled")
            break
        if time.monotonic() - started > limits.timeout_sec:
            result.plan_closed = False
            result.limits_hit.append("timeout")
            break
        if len(result.pages) >= limits.max_pages:
            result.plan_closed = False
            result.limits_hit.append("max_pages")
            break
        chosen, info = choose(queue, labels, profile, visits, start)
        queue.remove(chosen)
        _weight, depth, url = chosen
        if depth > limits.max_depth:
            continue
        if excluded(url, profile):
            continue
        if limits.respect_robots and robots_txt and not allowed(robots_txt, url, USER_AGENT):
            result.skipped_robots.append(url)
            progress(f"{url} · запрещено robots.txt")
            continue
        wait = delay - (time.monotonic() - last_request)
        if wait > 0 and last_request:
            time.sleep(min(wait, 2.0) if fetcher is None else 0)
        fetched = fetch(url)
        last_request = time.monotonic()
        if fetched.status == "blocked" or fetched.error in {"blocked_ip", "dns"}:
            result.failed.append({"url": url, "error": fetched.error or fetched.status})
            progress(f"{url} · заблокировано политикой")
            continue
        if fetched.http_status != 200 or not fetched.body:
            result.failed.append({"url": url, "error": fetched.error or f"HTTP {fetched.http_status}"})
            progress(f"{url} · ошибка загрузки")
            continue
        digest = hashlib.sha256(fetched.body).hexdigest()
        page = FetchedPage(
            url=fetched.final_url or url,
            body=fetched.body,
            content_type=fetched.content_type,
            http_status=fetched.http_status,
            sha256=digest,
            fetched_at=_now(),
            depth=depth,
        )
        result.pages.append(page)
        visits.update(info.get("topics") or [])
        progress(f"{page.url} · загружено")
        ctype = (page.content_type or "").lower()
        looks_html = "html" in ctype or page.body[:200].lower().find(b"<html") >= 0 or url.rstrip("/").count("/") <= 3
        if looks_html and depth < limits.max_depth:
            parsed = parse_html(
                page.body,
                snapshot_id="tmp",
                url=page.url,
                fetched_at=page.fetched_at,
                sha256=digest,
            )
            for link in parsed.links:
                href = urljoin(page.url, link.href)
                try:
                    norm, _ = normalize_public_url(href)
                except UrlPolicyError:
                    continue
                if not same_site(norm, domain):
                    result.skipped_external.append(norm)
                    continue
                if norm in seen:
                    continue
                seen.add(norm)
                labels[norm] = link.text
                queue.append((1, depth + 1, norm))
    if queue and result.plan_closed and not result.cancelled:
        # очередь могла остаться из-за глубины — это не обязательно незакрытый план
        pass
    if not result.pages and result.failed:
        result.plan_closed = False
    return result
