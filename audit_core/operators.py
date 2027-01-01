"""Безопасные декларативные операторы извлечения наблюдений."""

from __future__ import annotations

import re
from typing import Any

from audit_core.context import days_window, duration, find_money, header, money, norm
from audit_core.contracts import Block, Locator, Observation, ObservationContext, ParsedDocument, Table
from audit_core.profile_schema import CriterionSpec, ExtractorSpec
from audit_core.regex_safety import validate_pattern

PHONE_RE = re.compile(
    r"(?:\+7|8)[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}"
)
EMAIL_RE = re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I)
ORG_RE = re.compile(
    r"(?:ООО|АО|ПАО|ИП|Учебный центр|Магазин|Компания)\s*[«\"“]([^»\"”]{2,80})[»\"”]",
    re.I,
)
DATE_RE = re.compile(r"\b(\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})\b")
ZONE_RE = re.compile(
    r"(по\s+Москве|по\s+Санкт-Петербургу|по\s+России|по\s+РФ|в\s+пределах\s+МКАД|"
    r"по\s+городу|в\s+регионы)",
    re.I,
)
SERVICE_RE = re.compile(r"[«\"]([^»\"]{2,80})[»\"]")


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+|;\s+|,\s+(?=доставк)", text.strip(), flags=re.I)
    out = [p.strip() for p in parts if p.strip()]
    return out or ([text] if text else [])


def _has_negation(text: str, phrases: list[str]) -> bool:
    blob = norm(text).replace("ё", "е")
    defaults = [
        "не осуществляется",
        "не производится",
        "не подлежат",
        "не предусмотрен",
        "не предусмотрена",
        "не возвраща",
        "возврат не",
        "обмен не",
    ]
    for phrase in list(phrases) + defaults:
        if norm(phrase).replace("ё", "е") in blob:
            return True
    return False


def extract_org(documents: list[ParsedDocument]) -> str | None:
    for doc in documents:
        for block in doc.blocks:
            match = ORG_RE.search(block.text)
            if match:
                prefix = match.group(0)
                return " ".join(prefix.split())
        for table in doc.tables:
            for row in table.rows:
                match = ORG_RE.search(" ".join(row))
                if match:
                    return " ".join(match.group(0).split())
    return None


def _typed(value_type: str | None, raw: Any) -> Any:
    if raw is None:
        return None
    text = str(raw)
    if not value_type or value_type == "text":
        return text.strip() or None
    if value_type == "money_rub":
        amount = money(text)
        if amount is None:
            amount, _ = find_money(text)
        return amount
    if value_type == "duration":
        parsed = duration(text)
        return parsed[2] if parsed else None
    if value_type == "days":
        return days_window(text)
    if value_type == "date":
        match = DATE_RE.search(text)
        return match.group(1) if match else None
    if value_type == "contact_phone":
        match = PHONE_RE.search(text)
        return match.group(0) if match else None
    if value_type == "contact_email":
        match = EMAIL_RE.search(text)
        return match.group(0) if match else None
    if value_type == "boolean_negation":
        return _has_negation(text, [])
    return text.strip() or None


def _fill_types(fields: dict[str, Any], spec: ExtractorSpec, quote: str) -> dict[str, Any]:
    out = dict(fields)
    mapping = dict(spec.value_types)
    if spec.value_type and "value" not in mapping:
        mapping.setdefault("price_value", spec.value_type)
    for key, vt in mapping.items():
        source = out.get(key)
        if source is None and key == "price_value":
            source = out.get("price_raw") or quote
        if source is None and key in {"duration", "unit_or_period"}:
            source = out.get("duration_raw") or quote
        typed = _typed(vt, source if source is not None else quote)
        if typed is not None:
            out[key] = typed
    amount, token = find_money(quote)
    if amount is not None:
        # Берём сумму из цитаты целиком: regex профиля может захватить хвост «0 ₽».
        current = out.get("price_value")
        if current in (None, "", 0) or (isinstance(current, str) and money(current) in (None, 0)):
            out["price_value"] = amount
            out["currency"] = "RUB"
            out["price_raw"] = token
        elif isinstance(current, int) and current != amount and current < 1000:
            out["price_value"] = amount
            out["price_raw"] = token
    elif "price_value" in out and not isinstance(out.get("price_value"), int):
        typed_money = money(out.get("price_value"))
        if typed_money is not None:
            out["price_value"] = typed_money
            out.setdefault("currency", "RUB")
    if "duration" not in out or not out.get("duration"):
        parsed = duration(quote)
        if parsed:
            out["duration"] = parsed[2]
            out.setdefault("unit_or_period", parsed[2])
    if "unit_or_period" not in out and out.get("duration"):
        out["unit_or_period"] = out["duration"]
    if "return_window_days" not in out:
        days = days_window(quote)
        if days is not None and re.search(r"возврат|вернуть|обмен", quote, re.I):
            out["return_window_days"] = days
    phone = PHONE_RE.search(quote)
    email = EMAIL_RE.search(quote)
    if phone:
        out.setdefault("contact_phone", phone.group(0))
        out.setdefault("contact_type", "phone")
        out.setdefault("contact_value", phone.group(0))
    if email:
        out.setdefault("contact_email", email.group(0))
        if "contact_value" not in out:
            out["contact_type"] = "email"
            out["contact_value"] = email.group(0)
    zone = ZONE_RE.search(quote)
    if zone:
        out.setdefault("delivery_zone", norm(zone.group(1)))
    service = SERVICE_RE.search(quote)
    if service:
        out.setdefault("service", service.group(1).strip())
    date = DATE_RE.search(quote)
    if date:
        out.setdefault("effective_date", date.group(1))
        out.setdefault("date", date.group(1))
    org = ORG_RE.search(quote)
    if org:
        out.setdefault("organization_name", " ".join(org.group(0).split()))
        out.setdefault("organization", out["organization_name"])
    if spec.field_map:
        remapped = {}
        for src, dst in spec.field_map.items():
            if src in out:
                remapped[dst] = out[src]
        out.update(remapped)
    if "delivery_terms" not in out and re.search(r"доставк", quote, re.I):
        if re.search(r"дн|курьер|самовывоз|пункт выдачи|срок", quote, re.I):
            out["delivery_terms"] = quote[:180]
    if out.get("contact_phone") and not out.get("contact_value"):
        out["contact_value"] = out["contact_phone"]
        out.setdefault("contact_type", "phone")
    if out.get("contact_email") and not out.get("contact_value"):
        out["contact_value"] = out["contact_email"]
        out.setdefault("contact_type", "email")
    if out.get("organization_name") and not out.get("organization"):
        out["organization"] = out["organization_name"]
    return out


def _context_from_fields(fields: dict[str, Any], org: str | None) -> ObservationContext:
    value = fields.get("price_value")
    if value is None:
        value = fields.get("return_window_days")
    if value is None:
        value = fields.get("duration")
    return ObservationContext(
        organization=fields.get("organization") or fields.get("organization_name") or org,
        department=fields.get("department"),
        service=fields.get("service") or fields.get("program"),
        unit=fields.get("unit"),
        unit_or_period=fields.get("unit_or_period") or fields.get("duration"),
        delivery_zone=fields.get("delivery_zone"),
        channel_context=fields.get("channel_context") or fields.get("product_condition"),
        value=value,
        currency=fields.get("currency") or ("RUB" if fields.get("price_value") is not None else None),
        date=fields.get("date") or fields.get("effective_date"),
        extra={k: v for k, v in fields.items() if k not in ObservationContext.model_fields},
    )


def _obs(
    *,
    doc: ParsedDocument,
    quote: str,
    locator: Locator,
    fields: dict[str, Any],
    spec: ExtractorSpec,
    org: str | None,
    polarity: str,
    seq: list[int],
) -> Observation:
    seq[0] += 1
    filled = _fill_types(fields, spec, quote)
    if org:
        filled.setdefault("organization", org)
        filled.setdefault("organization_name", org)
    return Observation(
        obs_id=f"obs_{seq[0]:04d}",
        snapshot_id=doc.snapshot_id,
        url=doc.url,
        sha256=doc.sha256,
        quote=quote[:500],
        locator=locator,
        context=_context_from_fields(filled, org),
        polarity=polarity,  # type: ignore[arg-type]
        fields=filled,
        extractor_id=spec.id,
    )


def _match_columns(table: Table, columns: dict[str, list[str]]) -> dict[str, int] | None:
    heads = [header(h) for h in table.headers]
    found: dict[str, int] = {}
    for role, aliases in columns.items():
        alias_norm = [header(a) for a in aliases]
        for idx, head in enumerate(heads):
            if head in alias_norm or any(a and a in head for a in alias_norm):
                if role not in found:
                    found[role] = idx
    if len(found) < max(1, min(2, len(columns))):
        return None
    if not found:
        return None
    return found


def run_extractor(
    spec: ExtractorSpec,
    criterion: CriterionSpec,
    doc: ParsedDocument,
    org: str | None,
    seq: list[int],
) -> list[Observation]:
    if doc.format not in criterion.allowed_sources:
        return []
    if doc.parse_status != "ok":
        return []
    phrases = list(criterion.negation_phrases) + list(spec.negation_phrases)
    results: list[Observation] = []

    if spec.op == "table_columns_match":
        for table in doc.tables:
            mapping = _match_columns(table, spec.columns)
            if not mapping:
                continue
            for row_idx, row in enumerate(table.rows):
                fields = {}
                cells = []
                for role, col in mapping.items():
                    if col < len(row):
                        fields[role] = row[col]
                        cells.append(row[col])
                quote = " | ".join(cells) if cells else " | ".join(row)
                locator = (
                    table.row_locators[row_idx]
                    if row_idx < len(table.row_locators)
                    else table.locator
                )
                polarity = "contradicting" if _has_negation(quote, phrases) else "supporting"
                results.append(
                    _obs(
                        doc=doc,
                        quote=quote,
                        locator=locator,
                        fields=fields,
                        spec=spec,
                        org=org,
                        polarity=polarity,
                        seq=seq,
                    )
                )
        return results

    blocks: list[Block] = list(doc.blocks)
    if spec.op in {"text_regex", "keyword_proximity", "value_extract", "negation_guard", "html_xpath_text", "html_xpath_exists"}:
        for table in doc.tables:
            quote = " | ".join(table.headers)
            blocks.append(Block(text=quote, locator=table.locator, is_heading=True))
            for i, row in enumerate(table.rows):
                loc = table.row_locators[i] if i < len(table.row_locators) else table.locator
                blocks.append(Block(text=" | ".join(row), locator=loc))

    if spec.op == "text_regex" and spec.pattern:
        rx = validate_pattern(spec.pattern)
        for block in blocks:
            for sentence in _sentences(block.text) or [block.text]:
                for match in rx.finditer(sentence):
                    fields = {k: v for k, v in match.groupdict().items() if v}
                    quote = match.group(0)
                    polarity = "contradicting" if _has_negation(sentence, phrases) else "supporting"
                    if block.is_heading and not fields:
                        polarity = "navigation_hint"
                    results.append(
                        _obs(
                            doc=doc,
                            quote=sentence if len(sentence) < 400 else quote,
                            locator=block.locator,
                            fields=fields,
                            spec=spec,
                            org=org,
                            polarity=polarity,
                            seq=seq,
                        )
                    )
        return results

    if spec.op == "keyword_proximity":
        a_rx = [re.compile(re.escape(x), re.I) for x in spec.group_a]
        b_rx = [re.compile(re.escape(x), re.I) for x in spec.group_b]
        for block in blocks:
            for text in _sentences(block.text) or [block.text]:
                hits_a = [m.start() for rx in a_rx for m in rx.finditer(text)]
                hits_b = [m.start() for rx in b_rx for m in rx.finditer(text)]
                if not hits_a or not hits_b:
                    continue
                close = any(abs(i - j) <= spec.max_chars for i in hits_a for j in hits_b)
                if not close and len(text) > spec.max_chars:
                    continue
                amount, _ = find_money(text)
                parsed_dur = duration(text)
                days = days_window(text)
                fields: dict[str, Any] = {}
                polarity = "supporting"
                if _has_negation(text, phrases):
                    polarity = "contradicting"
                elif block.is_heading and amount is None and parsed_dur is None and days is None:
                    polarity = "navigation_hint"
                elif amount is None and parsed_dur is None and days is None and not PHONE_RE.search(text) and not EMAIL_RE.search(text):
                    polarity = "weak"
                results.append(
                    _obs(
                        doc=doc,
                        quote=text,
                        locator=block.locator,
                        fields=fields,
                        spec=spec,
                        org=org,
                        polarity=polarity,
                        seq=seq,
                    )
                )
        return results

    if spec.op == "value_extract":
        for block in blocks:
            typed = _typed(spec.value_type, block.text)
            if typed is None:
                continue
            fields = {"value": typed}
            if spec.value_type == "money_rub":
                fields["price_value"] = typed
                fields["currency"] = "RUB"
            polarity = "contradicting" if _has_negation(block.text, phrases) else "supporting"
            results.append(
                _obs(
                    doc=doc,
                    quote=block.text,
                    locator=block.locator,
                    fields=fields,
                    spec=spec,
                    org=org,
                    polarity=polarity,
                    seq=seq,
                )
            )
        return results

    if spec.op == "negation_guard":
        for block in blocks:
            if _has_negation(block.text, phrases or spec.negation_phrases):
                results.append(
                    _obs(
                        doc=doc,
                        quote=block.text,
                        locator=block.locator,
                        fields={},
                        spec=spec,
                        org=org,
                        polarity="contradicting",
                        seq=seq,
                    )
                )
        return results

    if spec.op in {"html_xpath_exists", "html_xpath_text"}:
        # XPath исполняется на этапе парсинга HTML; здесь ищем блоки с совпавшим путём или текстом.
        needle = (spec.xpath or "").rstrip("/").split("/")[-1]
        tag = re.sub(r"[^A-Za-z0-9]", "", needle.split("[")[0])
        for block in doc.blocks:
            path = block.locator.xpath or ""
            if tag and tag.lower() not in path.lower() and spec.op == "html_xpath_exists":
                continue
            if spec.op == "html_xpath_exists" or block.text.strip():
                polarity = "weak" if spec.op == "html_xpath_exists" else "supporting"
                results.append(
                    _obs(
                        doc=doc,
                        quote=block.text or path,
                        locator=block.locator,
                        fields={},
                        spec=spec,
                        org=org,
                        polarity=polarity,
                        seq=seq,
                    )
                )
        return results

    return results


def extract_for_criterion(
    criterion: CriterionSpec,
    documents: list[ParsedDocument],
    org: str | None,
) -> list[Observation]:
    seq = [0]
    found: list[Observation] = []
    seen = set()
    for spec in criterion.extractors:
        for doc in documents:
            for obs in run_extractor(spec, criterion, doc, org, seq):
                key = (obs.snapshot_id, obs.locator.label(), obs.quote, obs.polarity)
                if key in seen:
                    continue
                seen.add(key)
                found.append(obs)
    found.sort(key=lambda o: (o.snapshot_id, o.locator.label(), o.quote, o.obs_id))
    for i, obs in enumerate(found, 1):
        obs.obs_id = f"{criterion.criterion_id.lower()}_{i:03d}"
    return found
