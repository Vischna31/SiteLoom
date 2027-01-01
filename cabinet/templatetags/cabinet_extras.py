from django import template

from audit_core.statuses import STATUS_LABELS

register = template.Library()


@register.filter
def status_label(value):
    return STATUS_LABELS.get(value, value or "Не принято")


@register.filter
def locator_label(locator):
    if not locator:
        return ""
    kind = locator.get("kind")
    if kind == "html_xpath":
        return f"HTML · {locator.get('xpath') or ''}"
    if kind == "pdf_page":
        return f"PDF · стр. {locator.get('page')}"
    if kind == "pdf_table":
        row = locator.get("row")
        extra = f", строка {row}" if row else ""
        return f"PDF · стр. {locator.get('page')}{extra}"
    if kind == "sheet_cell":
        return f"XLSX · лист {locator.get('sheet')}, {locator.get('cell_range')}"
    if kind == "csv_cell":
        return f"CSV · {locator.get('cell_range')}"
    return kind or ""


@register.filter
def rubles(kopecks):
    try:
        value = int(kopecks)
    except (TypeError, ValueError):
        return kopecks
    rub = value // 100
    kop = value % 100
    text = f"{rub:,}".replace(",", " ")
    if kop:
        return f"{text},{kop:02d} ₽"
    return f"{text} ₽"
