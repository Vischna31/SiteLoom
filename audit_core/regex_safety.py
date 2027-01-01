"""Проверка регулярных выражений профиля: длина, вложенные квантификаторы, компиляция."""

from __future__ import annotations

import re

MAX_PATTERN_LEN = 250
_NESTED = re.compile(r"\([^)]*[+*][^)]*\)[+*{]")
_QUANT_QUANT = re.compile(r"[+*]{2,}|[+*]\?|\{\d+,\d*\}[+*]")


class UnsafePattern(ValueError):
    pass


def validate_pattern(pattern: str) -> re.Pattern:
    if not isinstance(pattern, str) or not pattern:
        raise UnsafePattern("Пустой шаблон")
    if len(pattern) > MAX_PATTERN_LEN:
        raise UnsafePattern(f"Шаблон длиннее {MAX_PATTERN_LEN} символов")
    if _NESTED.search(pattern) or _QUANT_QUANT.search(pattern):
        raise UnsafePattern("Шаблон содержит опасные вложенные квантификаторы")
    try:
        return re.compile(pattern, re.I | re.M)
    except re.error as exc:
        raise UnsafePattern(f"Шаблон не компилируется: {exc}") from exc


SAFE_XPATH = re.compile(
    r"^(/|//)[A-Za-z0-9_\-\[\]@=:'\"\s\./\*]+$"
)


def validate_xpath(expr: str) -> str:
    if not isinstance(expr, str) or not expr or len(expr) > 200:
        raise ValueError("Некорректный XPath")
    lowered = expr.casefold()
    for banned in ("document(", "eval", "javascript", "..", "ancestor", "following", "preceding"):
        if banned in lowered:
            raise ValueError(f"Запрещённая ось или функция XPath: {banned}")
    if not SAFE_XPATH.match(expr):
        raise ValueError("XPath содержит недопустимые символы")
    return expr
