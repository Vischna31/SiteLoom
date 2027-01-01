"""Жадный выбор URL по темам профиля: 1 / (1 + visits[topic])."""

from __future__ import annotations

import re
from collections import Counter
from urllib.parse import unquote, urlsplit

from audit_core.profile_schema import Profile


def _compiled_topics(profile: Profile) -> dict[str, re.Pattern]:
    out = {}
    for name, hint in profile.crawl_hints.topics.items():
        out[name] = re.compile(hint.url_or_anchor_regex, re.I)
    return out


def topics_for(url: str, label: str, patterns: dict[str, re.Pattern]) -> list[str]:
    path = unquote(urlsplit(url).path)
    text = (path + " " + (label or "")).casefold().replace("-", " ").replace("_", " ")
    return [name for name, pattern in patterns.items() if pattern.search(text)]


def excluded(url: str, profile: Profile) -> bool:
    pattern = profile.crawl_hints.excluded_path_regex
    if not pattern:
        return False
    path = unquote(urlsplit(url).path)
    return re.search(pattern, path) is not None


def choose(queue: list[tuple[int, int, str]], labels: dict[str, str], profile: Profile, visits: Counter, start_url: str):
    """queue items: (weight, depth, url)."""
    patterns = _compiled_topics(profile)
    first = next((q for q in queue if q[2] == start_url), None)
    if first:
        return first, dict(topics=topics_for(first[2], labels.get(first[2], ""), patterns), reason="Начальный адрес")
    candidates = [(q, topics_for(q[2], labels.get(q[2], ""), patterns)) for q in queue]
    if not any(topics for _, topics in candidates):
        chosen = min(queue)
        return chosen, dict(topics=[], reason="Тема не определена, обычный порядок")

    def rank(candidate):
        (weight, depth, url), topics = candidate
        gain = 0.0
        targets = []
        for topic in topics:
            hint = profile.crawl_hints.topics[topic]
            value = len(hint.criteria) / (1 + visits[topic])
            gain += value
            targets.extend(hint.criteria)
        pdf = unquote(urlsplit(url).path).lower().endswith((".pdf", ".xlsx", ".csv"))
        score = gain - 0.25 * weight - 0.5 * depth - 0.2 * pdf
        return -score, candidate[0], targets[:3], topics

    _neg, chosen, targets, topics = min(map(rank, candidates))
    return chosen, dict(topics=topics, targets=targets, reason="Поиск свидетельств по темам профиля")
