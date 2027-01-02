"""Детерминированная оценка документов по профилю. Без сети и Django."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from audit_core.context import compare, days_window, norm
from audit_core.contracts import (
    Applicability,
    AutoAssessment,
    CoverageSummary,
    CrawlMeta,
    CriterionResult,
    Denominators,
    EvaluationOutput,
    Observation,
    ParsedDocument,
)
from audit_core.evidence import assess
from audit_core.operators import extract_for_criterion, extract_org
from audit_core.profile_schema import CriterionSpec, Profile
from audit_core.statuses import LEGACY_TO_STATUS
from audit_core.sufficiency import measure
from audit_core.versions import ENGINE_VERSION

UNREADABLE = {"unreadable_scan", "corrupted", "encrypted", "error", "unsupported"}
GAP_PARSE = UNREADABLE | {"js_required_suspected"}


def _field_present(obs: Observation, field: str) -> bool:
    if field in obs.fields and obs.fields[field] not in (None, "", []):
        return True
    ctx = obs.context
    mapping = {
        "service": ctx.service,
        "program": ctx.service,
        "organization": ctx.organization,
        "organization_name": ctx.organization,
        "unit_or_period": ctx.unit_or_period,
        "duration": ctx.unit_or_period,
        "price_value": ctx.value if ctx.currency == "RUB" or isinstance(ctx.value, int) else None,
        "currency": ctx.currency,
        "delivery_zone": ctx.delivery_zone,
        "contact_value": obs.fields.get("contact_value") or obs.fields.get("contact_phone") or obs.fields.get("contact_email"),
        "contact_type": obs.fields.get("contact_type"),
        "return_window_days": obs.fields.get("return_window_days"),
    }
    value = mapping.get(field)
    return value not in (None, "", [])


def _verified(obs: Observation, required: list[str]) -> bool:
    """Наблюдение полезно, если несёт хотя бы одно обязательное поле либо явный сигнал."""
    if obs.polarity in {"navigation_hint", "weak"}:
        return False
    if not required:
        return obs.polarity in {"supporting", "contradicting"}
    return any(_field_present(obs, field) for field in required)


def _covers(observations: list[Observation], required: list[str]) -> bool:
    if not required:
        return bool(observations)
    return all(any(_field_present(obs, field) for obs in observations) for field in required)


def _coherent_doc(observations: list[Observation], required: list[str]) -> bool:
    if not required:
        return bool(observations)
    by_doc: dict[str, list[Observation]] = defaultdict(list)
    for obs in observations:
        by_doc[obs.snapshot_id].append(obs)
    return any(_covers(rows, required) for rows in by_doc.values())


def _compare_value(obs: Observation, field: str | None) -> str:
    if field and obs.fields.get(field) not in (None, ""):
        return str(obs.fields[field])
    if obs.context.value is not None:
        return str(obs.context.value)
    if obs.fields.get("return_window_days") is not None:
        return str(obs.fields["return_window_days"])
    if obs.fields.get("duration"):
        return str(obs.fields["duration"])
    return norm(obs.quote)[:80]


def _object_key(obs: Observation, keys: list[str]) -> tuple:
    values = []
    payload = {
        "organization": obs.context.organization,
        "service": obs.context.service,
        "unit_or_period": obs.context.unit_or_period,
        "duration": obs.context.unit_or_period,
        "delivery_zone": obs.context.delivery_zone,
        "channel_context": obs.context.channel_context,
        "format": obs.fields.get("format"),
        "branch": obs.context.department,
        "department": obs.context.department,
    }
    payload.update({k: obs.fields.get(k) for k in obs.fields})
    for key in keys:
        values.append(norm(payload.get(key) or ""))
    return tuple(values)


def _docs_parts(observations: list[Observation], required: list[str]) -> dict[str, set[str]]:
    docs: dict[str, set[str]] = defaultdict(set)
    for obs in observations:
        if obs.polarity not in {"supporting", "contradicting"}:
            continue
        for field in required:
            if _field_present(obs, field):
                docs[obs.snapshot_id].add(field)
        if not required:
            docs[obs.snapshot_id].add("signal")
    return docs


def _coverage_gaps(documents: list[ParsedDocument], crawl: CrawlMeta) -> list[str]:
    gaps = list(crawl.coverage_gaps)
    for doc in documents:
        if doc.parse_status in GAP_PARSE:
            gaps.append(f"{doc.url}: {doc.parse_status}")
        if doc.http_status and doc.http_status >= 400:
            gaps.append(f"{doc.url}: HTTP {doc.http_status}")
    if crawl.pages_skipped_robots:
        gaps.append(f"robots.txt запретил {crawl.pages_skipped_robots} URL")
    if crawl.limits_hit:
        gaps.extend(f"лимит: {item}" for item in crawl.limits_hit)
    if not crawl.plan_closed:
        gaps.append("план обхода не закрыт")
    # unique preserve order
    seen = set()
    out = []
    for item in gaps:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _applicability(
    criterion: CriterionSpec,
    prior: dict[str, CriterionResult],
    documents: list[ParsedDocument],
    crawl: CrawlMeta,
) -> Applicability:
    spec = criterion.applicability
    blob = " ".join(block.text for doc in documents for block in doc.blocks)
    if spec.not_applicable_if and spec.not_applicable_if.keywords_any:
        for word in spec.not_applicable_if.keywords_any:
            if norm(word) in norm(blob):
                return Applicability(state="not_applicable", basis=f"Найдена оговорка профиля: {word}")
    if spec.mode == "always":
        return Applicability(state="applicable", basis=spec.basis_text)
    cond = spec.condition
    if cond and cond.criterion_confirmed:
        other = prior.get(cond.criterion_confirmed)
        if other and other.auto_assessment.status == "confirmed":
            title = other.title or cond.criterion_confirmed
            return Applicability(state="applicable", basis=f"Подтверждён критерий {title}")
        if other and other.auto_assessment.status == "not_applicable":
            return Applicability(
                state="not_applicable",
                basis=f"Связанный критерий {cond.criterion_confirmed} не применим",
            )
        if (not crawl.plan_closed) or any(d.parse_status in GAP_PARSE for d in documents):
            return Applicability(
                state="unknown",
                basis="Связанный критерий не подтверждён из-за неполного покрытия",
            )
        return Applicability(
            state="unknown",
            basis=f"Не подтверждён связанный критерий {cond.criterion_confirmed}",
        )
    if cond and cond.keywords_any:
        if any(norm(word) in norm(blob) for word in cond.keywords_any):
            return Applicability(state="applicable", basis=spec.basis_text)
        if not crawl.plan_closed:
            return Applicability(state="unknown", basis="Признаки применимости не найдены, обход не завершён")
        return Applicability(state="not_applicable", basis="Признаки применимости не обнаружены")
    return Applicability(state="applicable", basis=spec.basis_text)


def _legacy_case(criterion: CriterionSpec, observations: list[Observation], crawl: CrawlMeta, applicability: Applicability, gaps: list[str]):
    scope = "yes" if applicability.state == "applicable" else ("no" if applicability.state == "not_applicable" else "unknown")
    sources = []
    by_doc: dict[str, list[Observation]] = defaultdict(list)
    for obs in observations:
        by_doc[obs.snapshot_id].append(obs)
    if not by_doc:
        sources.append(
            dict(
                id="none",
                state="blocked" if gaps else "read",
                reason="нет прочитанных источников" if gaps else "",
                facts=[],
            )
        )
    for sid, rows in by_doc.items():
        facts = []
        for obs in rows:
            if obs.polarity == "navigation_hint":
                continue
            verified = _verified(obs, criterion.required_fields) and obs.polarity == "supporting"
            link = "match" if verified else ("uncertain" if obs.polarity in {"weak", "supporting"} else "other")
            if obs.polarity == "contradicting" and _verified(obs, criterion.required_fields or []):
                link = "match"
                verified = True
            facts.append(
                dict(
                    value=_compare_value(obs, criterion.conflict_policy.compare_field) or obs.quote[:40],
                    link=link if link != "other" else "uncertain",
                    locator=obs.locator.label() or "loc",
                    verified=verified,
                )
            )
        sources.append(dict(id=sid, state="read", reason="", facts=facts))
    return dict(
        key=criterion.criterion_id,
        sources=sources,
        scope=scope,
        basis=applicability.basis or criterion.applicability.basis_text,
        plan_closed=crawl.plan_closed and not gaps,
    )


def _assess_criterion(
    criterion: CriterionSpec,
    documents: list[ParsedDocument],
    crawl: CrawlMeta,
    prior: dict[str, CriterionResult],
    org: str | None,
    gaps: list[str],
) -> CriterionResult:
    applicability = _applicability(criterion, prior, documents, crawl)
    observations = extract_for_criterion(criterion, documents, org)
    supporting = [o for o in observations if o.polarity == "supporting"]
    contradicting = [o for o in observations if o.polarity == "contradicting"]
    hints = [o for o in observations if o.polarity in {"navigation_hint", "weak"}]
    verified = [o for o in supporting if _verified(o, criterion.required_fields)]
    verified_contra = [o for o in contradicting if _verified(o, criterion.required_fields) or o.fields or True]

    parse_errors = [d for d in documents if d.parse_status in UNREADABLE]
    relevant_ok = [d for d in documents if d.parse_status == "ok" and d.format in criterion.allowed_sources]
    only_broken = bool(parse_errors) and not relevant_ok and not verified

    reasons: list[str] = []
    compatible_groups: list[list[str]] = []
    conflict_pairs: list[tuple[Observation, Observation]] = []

    keys = criterion.conflict_policy.same_object_keys
    compare_field = criterion.conflict_policy.compare_field
    pool = verified + [o for o in contradicting if o not in verified]
    for i, left in enumerate(verified):
        for right in verified[i + 1 :]:
            key_l = _object_key(left, keys)
            key_r = _object_key(right, keys)
            if key_l != key_r:
                if any(key_l) and any(key_r):
                    compatible_groups.append([left.obs_id, right.obs_id])
                continue
            lv = _compare_value(left, compare_field)
            rv = _compare_value(right, compare_field)
            typed_fields = {"price_value", "return_window_days", "duration", "price_raw"}
            if compare_field not in typed_fields and lv != rv:
                # Свободный текст одного факта из разных экстракторов не считаем конфликтом.
                if norm(lv) in norm(rv) or norm(rv) in norm(lv) or days_window(lv) == days_window(rv) != None:
                    compatible_groups.append([left.obs_id, right.obs_id])
                    continue
                if not str(lv).isdigit() and not str(rv).isdigit():
                    compatible_groups.append([left.obs_id, right.obs_id])
                    continue
            if lv != rv:
                # context.compare for prices when both numeric
                if isinstance(left.fields.get("price_value"), int) and isinstance(right.fields.get("price_value"), int):
                    decision = compare(
                        {
                            "organization": left.context.organization,
                            "service": left.context.service,
                            "unit_or_period": left.context.unit_or_period,
                            "delivery_zone": left.context.delivery_zone,
                            "channel_context": left.context.channel_context,
                            "price": (
                                f"{left.fields['price_value'] // 100}.{left.fields['price_value'] % 100:02d}"
                                if isinstance(left.fields.get("price_value"), int)
                                else left.fields.get("price_raw")
                            ),
                        },
                        {
                            "organization": right.context.organization,
                            "service": right.context.service,
                            "unit_or_period": right.context.unit_or_period,
                            "delivery_zone": right.context.delivery_zone,
                            "channel_context": right.context.channel_context,
                            "price": (
                                f"{right.fields['price_value'] // 100}.{right.fields['price_value'] % 100:02d}"
                                if isinstance(right.fields.get("price_value"), int)
                                else right.fields.get("price_raw")
                            ),
                        },
                        keys=keys,
                    )
                    if decision["state"] == "compatible":
                        compatible_groups.append([left.obs_id, right.obs_id])
                        continue
                    if decision["state"] == "unknown":
                        reasons.append("context_incomplete")
                        continue
                conflict_pairs.append((left, right))

    parts = criterion.sufficiency.parts or criterion.required_fields or ["signal"]
    docs_parts = _docs_parts(verified, criterion.required_fields)
    risks = set()
    if conflict_pairs:
        risks.add("conflict")
    measured = measure(
        parts,
        criterion.sufficiency.mode,
        docs_parts or {"": set()},
        risks,
        available=bool(relevant_ok) or bool(verified),
    )

    status = "insufficient"
    explanation = ""
    next_action = criterion.next_action_hint

    if applicability.state == "not_applicable":
        status = "not_applicable"
        explanation = applicability.basis
        reasons = []
    elif applicability.state == "unknown" and not verified:
        if (not crawl.plan_closed) or gaps:
            status = "incomplete_coverage"
            explanation = applicability.basis
            reasons = ["related_criterion_unconfirmed", "incomplete_coverage"]
        else:
            status = "insufficient"
            explanation = applicability.basis
            reasons = ["related_criterion_unconfirmed"]
    elif contradicting and (verified or verified_contra or any(o.polarity == "contradicting" for o in observations)):
        # explicit denial
        denial = [o for o in contradicting]
        if denial and (verified or any("возврат" in norm(o.quote) or "обмен" in norm(o.quote) or "доставк" in norm(o.quote) for o in denial)):
            status = "contradicted"
            explanation = "Найдено явное отрицание или несовместимое утверждение в проверенных материалах."
            supporting = verified
            contradicting = denial
        elif conflict_pairs:
            status = "contradicted"
            left, right = conflict_pairs[0]
            explanation = (
                f"Обнаружены несовместимые значения для одного контекста: "
                f"{_compare_value(left, compare_field)} и {_compare_value(right, compare_field)}."
            )
            supporting = [left]
            contradicting = [right.model_copy(update={"polarity": "contradicting"})]
        else:
            status = "contradicted"
            explanation = "Найдено отрицание проверяемого утверждения."
    elif conflict_pairs:
        status = "contradicted"
        left, right = conflict_pairs[0]
        explanation = (
            f"Для одного объекта и контекста указаны разные значения: "
            f"{left.quote.rstrip('.')} ↔ {right.quote.rstrip('.')}."
        )
        supporting = [left]
        contradicting = [right.model_copy(update={"polarity": "contradicting"})]
        next_action = "Сверьте актуальность источников и зафиксируйте итоговое решение."
    elif only_broken:
        corrupt = any(d.parse_status in {"corrupted", "encrypted", "error"} for d in parse_errors)
        status = "technical_error" if corrupt else "incomplete_coverage"
        explanation = "Единственные релевантные документы не удалось прочитать."
        reasons = [d.parse_status for d in parse_errors]
    elif (
        len(verified) >= criterion.sufficiency.min_verified_observations
        and _covers(verified, criterion.required_fields)
    ):
        if criterion.sufficiency.require_coherence_in_single_doc and not _coherent_doc(
            verified, criterion.required_fields
        ):
            status = "insufficient"
            explanation = "Обязательные поля найдены, но разнесены по разным документам."
            reasons = ["distributed_fields"]
        else:
            status = "confirmed"
            explanation = "Найдены проверяемые наблюдения с обязательными полями, противоречий в том же контексте нет."
            if compatible_groups:
                explanation += " Различающийся контекст (срок, зона, канал) показан отдельно и не считается конфликтом."
            reasons = []
    elif hints and not verified:
        status = "insufficient"
        explanation = "Найден заголовок или слабый сигнал без содержания."
        reasons = ["heading_without_substance"]
    elif gaps and not verified:
        status = "incomplete_coverage"
        explanation = "Релевантные материалы прочитаны не полностью."
        reasons = ["coverage_gap"] + [g for g in gaps[:4]]
    elif parse_errors and not verified:
        status = "incomplete_coverage"
        explanation = "Часть документов недоступна для текстового разбора."
        reasons = [d.parse_status for d in parse_errors]
    else:
        status = "insufficient"
        explanation = "Подтверждающих фактов недостаточно или найдены только слабые сигналы."
        reasons = ["missing_required_fields"] if observations else ["no_observations"]
        if not crawl.plan_closed:
            status = "incomplete_coverage"
            reasons = ["plan_not_closed"]

    if status in {"insufficient", "incomplete_coverage", "technical_error"} and not reasons:
        reasons = ["abstain"]

    # Keep evidence.assess as a witness of the ported sufficiency logic (single-field).
    try:
        legacy = assess(_legacy_case(criterion, observations, crawl, applicability, gaps if status != "confirmed" else []))
        mapped = LEGACY_TO_STATUS.get(legacy["code"])
        if status == "confirmed" and mapped == "conflict" and conflict_pairs:
            status = "contradicted"
    except ValueError:
        legacy = None

    auto = AutoAssessment(
        status=status,  # type: ignore[arg-type]
        explanation=explanation,
        abstention_reasons=reasons if status != "confirmed" and status != "contradicted" and status != "not_applicable" else [],
        next_action=next_action,
        supporting_observations=verified if status != "contradicted" else (supporting or verified),
        contradicting_observations=contradicting if status == "contradicted" else [],
        navigation_hints=hints,
        compatible_groups=compatible_groups,
    )
    def _dedupe(rows):
        seen = set()
        out = []
        for obs in rows:
            key = (obs.snapshot_id, obs.locator.label(), obs.quote)
            if key in seen:
                continue
            seen.add(key)
            out.append(obs)
        return out

    auto.supporting_observations = _dedupe(auto.supporting_observations)
    auto.contradicting_observations = _dedupe(auto.contradicting_observations)
    auto.navigation_hints = _dedupe(auto.navigation_hints)
    if status == "confirmed":
        auto.supporting_observations = _dedupe(verified)
    if status == "contradicted" and conflict_pairs and not auto.contradicting_observations:
        auto.supporting_observations = [conflict_pairs[0][0]]
        auto.contradicting_observations = [
            conflict_pairs[0][1].model_copy(update={"polarity": "contradicting"})
        ]
    return CriterionResult(
        criterion_id=criterion.criterion_id,
        title=criterion.title,
        statement=criterion.statement,
        applicability=applicability if applicability.state != "unknown" else Applicability(state="unknown", basis=applicability.basis),
        auto_assessment=auto,
        human_decision=None,
    )


def _denominators(results: list[CriterionResult]) -> Denominators:
    counts = {s: 0 for s in (
        "confirmed",
        "contradicted",
        "insufficient",
        "not_applicable",
        "technical_error",
        "incomplete_coverage",
    )}
    human = 0
    applicable = 0
    for item in results:
        counts[item.auto_assessment.status] += 1
        if item.auto_assessment.status != "not_applicable":
            applicable += 1
        if item.human_decision is not None:
            human += 1
    return Denominators(
        total_criteria=len(results),
        applicable=applicable,
        confirmed=counts["confirmed"],
        contradicted=counts["contradicted"],
        insufficient=counts["insufficient"],
        not_applicable=counts["not_applicable"],
        technical_error=counts["technical_error"],
        incomplete_coverage=counts["incomplete_coverage"],
        human_decided=human,
    )


def evaluate(
    documents: list[ParsedDocument] | list[dict[str, Any]],
    profile: Profile | dict[str, Any],
    crawl_meta: CrawlMeta | dict[str, Any],
) -> EvaluationOutput:
    docs = [d if isinstance(d, ParsedDocument) else ParsedDocument.model_validate(d) for d in documents]
    prof = profile if isinstance(profile, Profile) else Profile.model_validate(profile)
    crawl = crawl_meta if isinstance(crawl_meta, CrawlMeta) else CrawlMeta.model_validate(crawl_meta)
    docs = sorted(docs, key=lambda d: (d.snapshot_id, d.url))
    org = extract_org(docs)
    gaps = _coverage_gaps(docs, crawl)
    prior: dict[str, CriterionResult] = {}
    results: list[CriterionResult] = []
    # Сначала критерии без зависимостей, затем условные.
    ordered = sorted(
        prof.criteria,
        key=lambda c: (0 if c.applicability.mode == "always" else 1, c.criterion_id),
    )
    # Стабильный порядок как в профиле, но зависимости считаем после always.
    always = [c for c in prof.criteria if c.applicability.mode == "always"]
    conditional = [c for c in prof.criteria if c.applicability.mode != "always"]
    for criterion in always + conditional:
        result = _assess_criterion(criterion, docs, crawl, prior, org, gaps)
        prior[criterion.criterion_id] = result
        results.append(result)
    # Вернуть в порядке профиля
    by_id = {r.criterion_id: r for r in results}
    ordered_results = [by_id[c.criterion_id] for c in prof.criteria]
    parse_issues = []
    for doc in docs:
        parse_issues.extend(f"{doc.snapshot_id}: {issue}" for issue in doc.issues)
        if doc.parse_status != "ok":
            parse_issues.append(f"{doc.snapshot_id}: {doc.parse_status}")
    coverage = CoverageSummary(
        pages_fetched=crawl.pages_fetched or len(docs),
        pages_failed=crawl.pages_failed,
        pages_skipped_robots=crawl.pages_skipped_robots,
        limits_hit=list(crawl.limits_hit),
        coverage_gaps=gaps,
        parse_issues=parse_issues,
    )
    return EvaluationOutput(
        engine_version=ENGINE_VERSION,
        profile_id=prof.profile_id,
        profile_version=prof.profile_version,
        criteria_results=ordered_results,
        coverage=coverage,
        denominators=_denominators(ordered_results),
    )
