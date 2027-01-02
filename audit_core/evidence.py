"""Достаточность доказательств по одному полю. Порт app/algorithms/evidence.py без CLI."""

from audit_core.statuses import LEGACY_LABELS


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def assess(case):
    """На входе уже проверенные и нормализованные записи. Сеть и LLM не нужны."""
    key = case["key"]
    require(nonempty(key), "Нужен ключ контекста")
    rows = case["sources"]
    require(isinstance(rows, list), "Нужен список источников")
    scope = case["scope"]
    require(scope in ("yes", "no", "unknown"), "Неизвестная применимость")
    require(nonempty(case["basis"]), "Нужно основание применимости")
    require(type(case["plan_closed"]) is bool, "Нужен признак завершения поиска")
    result = dict(
        key=key,
        basis=case["basis"],
        presence=None,
        consistency=None,
        bounds=None,
        witnesses={},
        uncertain=[],
        gaps=[],
        next_actions=[],
    )

    def finish(code):
        return dict(result, code=code, status=LEGACY_LABELS[code])

    if scope != "yes":
        if scope == "unknown":
            result["next_actions"].append("Установить применимость правила")
        return finish("excluded" if scope == "no" else "review")

    seen, confirmed, possible = set(), {}, set()
    gaps, uncertain = result["gaps"], result["uncertain"]
    if not rows or not case["plan_closed"]:
        gaps.append("План поиска пуст или не закрыт")
    for row in rows:
        sid, state = row["id"], row["state"]
        require(nonempty(sid) and sid not in seen, "ID источника пуст или повторён")
        seen.add(sid)
        require(state in ("read", "partial", "blocked"), "Неизвестный статус чтения")
        if state != "read":
            require(nonempty(row["reason"]), "Укажите причину пропуска")
            gaps.append(sid + " — " + row["reason"])
        facts = row["facts"]
        require(
            isinstance(facts, list) and (state != "blocked" or not facts),
            "Недопустимый список фактов",
        )
        for fact in facts:
            value, link, loc = fact["value"], fact["link"], fact["locator"]
            require(
                nonempty(value) and value == value.strip() and nonempty(loc),
                "Нужно нормализованное значение и место в источнике",
            )
            require(link in ("match", "other", "uncertain"), "Неизвестная связь")
            require(type(fact["verified"]) is bool, "Нужен признак сверки")
            if link == "other":
                continue
            witness = dict(source=sid, locator=loc)
            if link == "match" and fact["verified"]:
                confirmed.setdefault(value, []).append(witness)
            else:
                possible.add(value)
                uncertain.append(dict(witness, value=value))
    result["witnesses"] = confirmed
    lo = min(2, len(confirmed))
    hi = 2 if gaps else min(2, len(set(confirmed) | possible))
    result.update(
        bounds=[lo, hi],
        presence="yes" if lo else ("no_in_scope" if not hi else "unknown"),
        consistency=(
            "conflict"
            if lo == 2
            else "unknown"
            if hi == 2
            else "single"
            if lo == 1
            else "not_assessed"
        ),
    )
    actions = result["next_actions"]
    if lo == 2:
        actions.append("Сверить контекст и источники разных значений")
    if uncertain:
        actions.append("Проверить извлечение и принадлежность кандидатов")
    if gaps:
        actions.append("Закрыть пропуски в плане поиска")
    if lo == 2:
        return finish("conflict")
    if lo == 1:
        return finish("present")
    if uncertain:
        return finish("review")
    if gaps:
        return finish("incomplete")
    actions.append("Уточнить место публикации в пределах заданного контекста")
    return finish("missing")
