"""Связность документа: порт measure() без глобального каталога из 45 критериев."""


def measure(parts, mode, docs, risks, available):
    """Оценить, собраны ли части подтверждения в одном документе.

    parts — требуемые части критерия из профиля, не фиксированный медицинский каталог.
    """
    parts = set(parts)
    if not parts:
        raise ValueError("Нужен непустой набор частей критерия")
    if mode not in ("any", "all"):
        raise ValueError("Режим достаточности должен быть any или all")

    def score(found):
        values = parts.intersection(found)
        return int(bool(values)) if mode == "any" else len(values) / len(parts)

    union = set().union(*docs.values()) if docs else set()
    joint = max(map(score, docs.values()), default=0)
    total = score(union)
    state = (
        "review"
        if risks
        else "unavailable"
        if not available
        else "unknown"
        if not total
        else "coherent"
        if joint == 1
        else "distributed"
        if total == 1
        else "partial"
    )
    return dict(
        state=state,
        joint=joint if available else None,
        total=total if available else None,
        mode=mode,
        found=sorted(parts & union),
        missing=sorted(parts - union) if total < 1 and available else [],
        risks=sorted(risks),
        documents=len(docs),
    )
