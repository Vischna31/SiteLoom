"""Достаточность фактов по инвентарю объектов. Порт sufficiency39.evaluate без изменений логики."""


def _identifier(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def evaluate(inventory, evidence, *, scope, complete):
    """Оценить перечисленные объекты. Границы долей относятся только к этому списку."""
    if not isinstance(inventory, list) or not inventory or not all(map(_identifier, inventory)):
        raise ValueError("Нужен непустой список строковых идентификаторов без краевых пробелов")
    signs = {target: set() for target in inventory}
    total = len(inventory)
    if len(signs) != total:
        raise ValueError("Идентификаторы объектов должны быть уникальны")
    if not _identifier(scope) or type(complete) is not bool:
        raise ValueError("Некорректная область оценки или признак полноты")
    if not isinstance(evidence, list):
        raise ValueError("Факты должны быть списком")

    for index, fact in enumerate(evidence):
        if (
            not isinstance(fact, dict)
            or fact.keys() != {"target", "scope", "verified", "outcome"}
            or not _identifier(fact["target"])
            or not _identifier(fact["scope"])
            or type(fact["verified"]) is not bool
            or fact["outcome"] not in ("pass", "fail", "unknown")
        ):
            raise ValueError(f"Некорректный факт с индексом {index}")
        if fact["scope"] != scope:
            continue
        if fact["target"] not in signs:
            raise ValueError(f"Объект факта с индексом {index} отсутствует в перечне")
        if fact["verified"] and fact["outcome"] != "unknown":
            signs[fact["target"]].add(fact["outcome"])

    passed = sum(values == {"pass"} for values in signs.values())
    failed = sum(values == {"fail"} for values in signs.values())
    conflicts = sum(len(values) == 2 for values in signs.values())
    missing = total - passed - failed - conflicts
    if complete and passed == total:
        label = "support"
    elif complete and failed == total:
        label = "refute"
    elif passed and failed:
        label = "partial"
    else:
        label = "unknown"
    return dict(
        label=label,
        total=total,
        passed=passed,
        failed=failed,
        conflicts=conflicts,
        missing=missing,
        coverage=(passed + failed) / total,
        contradiction=conflicts / total,
        lower=passed / total,
        upper=1 - failed / total,
    )
