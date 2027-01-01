"""Нормализация сумм, сроков и сравнение контекстов. Порт context.py без медицинских колонок."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

CONTEXT_KEYS = (
    "organization",
    "department",
    "branch",
    "service",
    "unit",
    "unit_or_period",
    "duration",
    "delivery_zone",
    "channel_context",
    "currency",
    "format",
    "plan",
)


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def money(value):
    """Целые копейки либо None для битой, смешанной или нерублёвой цены."""
    s = "0" if value == 0 and type(value) is int else norm(value)
    m = re.fullmatch(
        r"([0-9]{1,12}|[0-9]{1,3}(?: [0-9]{3}){1,3})(?:[,.]([0-9]{1,2}))?\s*(?:₽|руб\.?|рублей|рубля|рубль|р\.|rub)?",
        s,
    )
    if not m:
        return None
    return int(m[1].replace(" ", "")) * 100 + int((m[2] or "").ljust(2, "0"))


MONEY_TOKEN = r"(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d{1,12})(?:[.,]\d{1,2})?\s*(?:₽|руб\.?|рублей|рубля|рубль)"


def find_money(text: str):
    """Найти первую рублёвую сумму в свободном тексте."""
    raw = str(text or "")
    match = re.search(MONEY_TOKEN, raw, re.I)
    if not match:
        return None, None
    token = match.group(0)
    amount = money(token)
    return amount, token


def find_all_money(text: str):
    found = []
    for match in re.finditer(MONEY_TOKEN, str(text or ""), re.I):
        amount = money(match.group(0))
        if amount is not None:
            found.append((amount, match.group(0), match.start()))
    return found


def period(value):
    s = norm(value)
    try:
        if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", s):
            return datetime.strptime(s, "%d.%m.%Y").date()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return date.fromisoformat(s)
    except ValueError:
        pass
    return None


DURATION_RE = re.compile(
    r"(\d+)\s*(месяц(?:а|ев)?|недел[яиь]|дн(?:я|ей)|час(?:а|ов)?|ак\.?\s*ч(?:ас(?:а|ов)?)?)",
    re.I,
)


def duration(value):
    """Нормализованная длительность: (количество, единица) или None."""
    s = norm(value).replace("ё", "е")
    match = DURATION_RE.search(s)
    if not match:
        return None
    count = int(match.group(1))
    unit = match.group(2)
    if unit.startswith("месяц"):
        unit = "месяц"
    elif unit.startswith("недел"):
        unit = "неделя"
    elif unit.startswith("дн"):
        unit = "день"
    elif unit.startswith("час"):
        unit = "час"
    else:
        unit = "ак.ч"
    return count, unit, f"{count} {unit}"


def days_window(value):
    s = norm(value)
    match = re.search(r"(?<!\d)(\d{1,3})\s*(?:календарн\w+\s+)?дн", s)
    if match:
        return int(match.group(1))
    if re.fullmatch(r"\d{1,3}", s):
        return int(s)
    return None


def prepare(row, keys=None):
    keys = keys or CONTEXT_KEYS
    d = {k: norm(row.get(k)) for k in keys}
    d["price"] = money(row.get("price") if row.get("price") is not None else row.get("price_value"))
    d["start"] = period(row.get("start"))
    d["end"] = period(row.get("end"))
    return d


def compare(left, right, keys=None):
    return decide(prepare(left, keys), prepare(right, keys), keys=keys)


def decide(a, b, keys=None):
    """Сопоставить две записи. Разный срок или зона доставки — совместимый контекст."""
    keys = keys or (
        "organization",
        "service",
        "unit_or_period",
        "delivery_zone",
        "channel_context",
        "format",
    )
    missing = []
    different = []
    labels = {
        "organization": "организация",
        "service": "услуга",
        "unit_or_period": "период или единица",
        "unit": "единица расчёта",
        "delivery_zone": "зона доставки",
        "channel_context": "канал или категория",
        "format": "формат",
        "branch": "филиал",
        "department": "подразделение",
    }
    for key in keys:
        left, right = a.get(key) or "", b.get(key) or ""
        if not left or not right:
            if left or right:
                missing.append(labels.get(key, key))
            continue
        if left != right:
            different.append(labels.get(key, key))
    delta = None if a.get("price") is None or b.get("price") is None else abs(a["price"] - b["price"])
    if different:
        state, reason = "compatible", "Различается контекст — " + ", ".join(different)
    elif missing and delta not in (0, None):
        state, reason = "unknown", "Нужно уточнить — " + ", ".join(missing)
    elif a.get("price") is None or b.get("price") is None:
        if different:
            state, reason = "compatible", "Различается контекст — " + ", ".join(different)
        elif a.get("value") and b.get("value") and a.get("value") != b.get("value"):
            state, reason = "conflict", "Разные значения при совпадающем контексте"
        else:
            state, reason = "compatible", "Контекст не противоречит"
    elif delta == 0:
        state, reason = "compatible", "Точные цены совпадают"
    else:
        state, reason = "conflict", "Разные точные цены при совпадающих условиях"
    return dict(
        state=state,
        reason=reason,
        missing=missing,
        different=different,
        delta_kopecks=delta,
    )


def header(raw):
    return " ".join(re.sub(r"[.,():]", " ", norm(raw).replace("ё", "е")).split())
