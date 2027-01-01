"""Шесть статусов автовывода и подписи для интерфейса."""

STATUSES = (
    "confirmed",
    "contradicted",
    "insufficient",
    "not_applicable",
    "technical_error",
    "incomplete_coverage",
)

STATUS_LABELS = {
    "confirmed": "Подтверждено",
    "contradicted": "Противоречие",
    "insufficient": "Недостаточно данных",
    "not_applicable": "Не применимо",
    "technical_error": "Техническая ошибка",
    "incomplete_coverage": "Неполное покрытие",
}

# Соответствие исходным кодам оценщика evidence.assess.
LEGACY_TO_STATUS = {
    "present": "confirmed",
    "conflict": "contradicted",
    "missing": "insufficient",
    "incomplete": "incomplete_coverage",
    "review": "insufficient",
    "excluded": "not_applicable",
}

LEGACY_LABELS = {
    "present": "Подтверждено",
    "conflict": "Расхождение",
    "missing": "Не найдено в проверенных материалах",
    "incomplete": "Не проверено",
    "review": "Требует проверки",
    "excluded": "Не применимо",
}
