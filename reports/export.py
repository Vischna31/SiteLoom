"""Единый агрегатор сводки для UI, API, HTML и JSON."""

from __future__ import annotations

import base64
import hashlib
import html
import json
from typing import Any

EXPORT_CSS = """
    body { font-family: "Liberation Sans", "DejaVu Sans", sans-serif; margin: 2rem; color: #1b1b1b; }
    table { border-collapse: collapse; width: 100%; }
    th, td { border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; vertical-align: top; }
    blockquote { background: #f6f3ee; padding: 0.6rem 0.8rem; }
    .meta { color: #555; font-size: 0.9rem; }
    .disclaimer { background: #eef4ea; padding: 0.8rem; }
"""


def export_style_csp() -> str:
    digest = base64.b64encode(hashlib.sha256(EXPORT_CSS.encode("utf-8")).digest()).decode("ascii")
    return (
        "default-src 'self'; script-src 'self'; "
        f"style-src 'self' 'sha256-{digest}'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )

from audit_core.contracts import EvaluationOutput
from audit_core.statuses import STATUS_LABELS


def build_report(
    evaluation: EvaluationOutput | dict[str, Any],
    *,
    audit_id: str = "",
    target_url: str = "",
    title: str = "Отчёт SiteLoom",
    human_decisions: dict[str, dict] | None = None,
) -> dict[str, Any]:
    data = evaluation.model_dump() if isinstance(evaluation, EvaluationOutput) else dict(evaluation)
    decisions = human_decisions or {}
    criteria = []
    human_decided = 0
    for item in data["criteria_results"]:
        row = dict(item)
        decision = decisions.get(item["criterion_id"]) or item.get("human_decision")
        row["human_decision"] = decision
        if decision:
            human_decided += 1
        auto = row["auto_assessment"]
        auto["status_label"] = STATUS_LABELS.get(auto["status"], auto["status"])
        criteria.append(row)
    denom = dict(data["denominators"])
    denom["human_decided"] = human_decided
    return {
        "title": title,
        "audit_id": audit_id,
        "target_url": target_url,
        "engine_version": data["engine_version"],
        "profile_id": data["profile_id"],
        "profile_version": data["profile_version"],
        "disclaimer": (
            "SiteLoom показывает проверяемый технический аудит с координатами источников. "
            "Это не юридическое заключение."
        ),
        "denominators": denom,
        "coverage": data["coverage"],
        "criteria_results": criteria,
    }


def export_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _obs_html(obs: dict[str, Any], kind: str) -> str:
    loc = obs.get("locator") or {}
    loc_label = loc.get("kind", "")
    if loc.get("xpath"):
        loc_label += " · " + loc["xpath"]
    if loc.get("page") is not None:
        loc_label += f" · стр. {loc['page']}"
    if loc.get("row") is not None:
        loc_label += f", строка {loc['row']}"
    if loc.get("sheet"):
        loc_label += f" · лист {loc['sheet']}"
    if loc.get("cell_range"):
        loc_label += f" · {loc['cell_range']}"
    ctx = obs.get("context") or {}
    ctx_bits = []
    for key in ("organization", "service", "unit_or_period", "delivery_zone", "value", "currency", "date"):
        if ctx.get(key) not in (None, ""):
            shown = ctx[key]
            if key == "value" and isinstance(shown, int) and ctx.get("currency") == "RUB":
                rub, kop = divmod(shown, 100)
                shown = f"{rub} ₽" if not kop else f"{rub},{kop:02d} ₽"
            ctx_bits.append(f"{key}={shown}")
    return (
        f"<article class='obs {kind}'>"
        f"<p><strong>{_esc(kind)}</strong> · {_esc(obs.get('url'))} · {_esc(loc_label)}</p>"
        f"<blockquote>{_esc(obs.get('quote'))}</blockquote>"
        f"<p class='meta'>SHA-256: {_esc(obs.get('sha256'))} · снимок {_esc(obs.get('snapshot_id'))}</p>"
        f"<p class='meta'>{_esc(' | '.join(ctx_bits))}</p>"
        f"</article>"
    )


def export_html(report: dict[str, Any]) -> str:
    d = report["denominators"]
    cov = report["coverage"]
    rows = []
    details = []
    for item in report["criteria_results"]:
        auto = item["auto_assessment"]
        human = item.get("human_decision")
        human_label = STATUS_LABELS.get(human["status"], human["status"]) if human else "Не принято"
        rows.append(
            "<tr>"
            f"<td>{_esc(item['criterion_id'])}</td>"
            f"<td>{_esc(item.get('title'))}</td>"
            f"<td>{_esc(auto.get('status_label'))}</td>"
            f"<td>{_esc(human_label)}</td>"
            f"<td>{_esc(auto.get('explanation'))}</td>"
            "</tr>"
        )
        obs_html = "".join(_obs_html(o, "подтверждающее") for o in auto.get("supporting_observations") or [])
        obs_html += "".join(_obs_html(o, "противоречащее") for o in auto.get("contradicting_observations") or [])
        hints = ""
        reasons = ", ".join(auto.get("abstention_reasons") or []) or "—"
        rationale = _esc(human.get("rationale")) if human else "—"
        details.append(
            f"<section class='criterion' id='{_esc(item['criterion_id'])}'>"
            f"<h2>{_esc(item['criterion_id'])} · {_esc(item.get('title'))}</h2>"
            f"<p>{_esc(item.get('statement'))}</p>"
            f"<p>Автовывод: <strong>{_esc(auto.get('status_label'))}</strong>. "
            f"Решение специалиста: <strong>{_esc(human_label)}</strong></p>"
            f"<p>{_esc(auto.get('explanation'))}</p>"
            f"<p>Причины воздержания: {_esc(reasons)}</p>"
            f"<p>Следующий шаг: {_esc(auto.get('next_action'))}</p>"
            f"<p>Основание специалиста: {rationale}</p>"
            f"{obs_html}{hints}"
            "</section>"
        )
    applicable = d["applicable"]
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <title>{_esc(report['title'])}</title>
  <style>{EXPORT_CSS}</style>
</head>
<body>
  <h1>{_esc(report['title'])}</h1>
  <p>Профиль: {_esc(report['profile_id'])} v{_esc(report['profile_version'])} · движок {_esc(report['engine_version'])}</p>
  <p>Адрес: {_esc(report.get('target_url'))} · задание {_esc(report.get('audit_id'))}</p>
  <p class="disclaimer">{_esc(report['disclaimer'])}</p>
  <h2>Сводка для руководителя</h2>
  <ul>
    <li>Подтверждено: {d['confirmed']} / {applicable} применимых (всего критериев: {d['total_criteria']})</li>
    <li>Требуют исправления: {d['contradicted']} / {applicable}</li>
    <li>Недостаточно данных: {d['insufficient']} / {applicable}</li>
    <li>Неполное покрытие: {d['incomplete_coverage']} / {applicable}</li>
    <li>Техническая ошибка: {d['technical_error']} / {applicable}</li>
    <li>Не применимо: {d['not_applicable']} / {d['total_criteria']}</li>
    <li>Решения специалиста: {d['human_decided']} / {d['total_criteria']}</li>
  </ul>
  <h2>Покрытие</h2>
  <p>Страниц загружено: {cov['pages_fetched']} · ошибки: {cov['pages_failed']} · robots.txt: {cov['pages_skipped_robots']}</p>
  <p>{_esc(cov.get('static_mode_note'))}</p>
  <p>Пропуски: {_esc('; '.join(cov.get('coverage_gaps') or []) or 'нет')}</p>
  <h2>Критерии</h2>
  <table>
    <thead><tr><th>Код</th><th>Критерий</th><th>Автовывод</th><th>Специалист</th><th>Объяснение</th></tr></thead>
    <tbody>
      {''.join(rows)}
    </tbody>
  </table>
  {''.join(details)}
</body>
</html>
"""
