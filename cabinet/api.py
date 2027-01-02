from ninja import NinjaAPI, Schema
from ninja.errors import HttpError
from django.conf import settings
from django.http import HttpResponse

from audit_core.profile_loader import discover_profiles
from cabinet.models import AuditJob, CriterionResult, IdempotencyRecord, ManualDecision, Snapshot
from cabinet.roles import can_decide, can_run
from cabinet.services import body_hash, decisions_map, new_public_id, refresh_report
from crawler.url_policy import UrlPolicyError, normalize_public_url
from reports.export import export_html, export_json

api = NinjaAPI(title="SiteLoom API", version="1.0.0")


class LimitsIn(Schema):
    max_pages: int = 30
    max_depth: int = 3
    timeout_sec: int = 180


class AuditIn(Schema):
    profile_id: str
    profile_version: str | None = None
    target_url: str
    limits: LimitsIn | None = None
    mode: str = "crawl"
    fixture_id: str | None = None


class DecisionIn(Schema):
    status: str
    rationale: str


def _org(request):
    if not request.user.is_authenticated:
        raise HttpError(401, "Требуется вход")
    membership = getattr(request.user, "membership", None)
    if membership is None:
        raise HttpError(404, "Не найдено")
    return membership


def _job(request, audit_id: str) -> AuditJob:
    membership = _org(request)
    try:
        return AuditJob.objects.get(organization=membership.organization, public_id=audit_id)
    except AuditJob.DoesNotExist as exc:
        raise HttpError(404, "Не найдено") from exc


@api.get("/profiles")
def list_profiles(request, active: bool = True):
    _org(request)
    return [
        {
            "profile_id": p.profile_id,
            "profile_version": p.profile_version,
            "title": p.title,
            "criteria": [c.criterion_id for c in p.criteria],
        }
        for p in discover_profiles()
    ]


@api.post("/audits")
def create_audit(request, payload: AuditIn):
    membership = _org(request)
    if not can_run(membership.role):
        raise HttpError(403, "Недостаточно прав")
    key = request.headers.get("Idempotency-Key")
    if not key:
        raise HttpError(400, "Нужен заголовок Idempotency-Key")
    digest = body_hash(payload.dict())
    existing = IdempotencyRecord.objects.filter(organization=membership.organization, key=key).first()
    if existing:
        if existing.body_hash != digest:
            raise HttpError(409, "Тот же ключ с другим телом")
        job = existing.job
        return api.create_response(
            request,
            {
                "audit_id": job.public_id,
                "status": job.status,
                "profile_id": job.profile_id,
                "profile_version": job.profile_version,
                "engine_version": job.engine_version,
                "created_at": job.created_at.isoformat(),
            },
            status=200,
        )
    from cabinet.services import active_job_count, resolve_fixture_dir

    if active_job_count(membership.organization) >= 5:
        raise HttpError(429, "Слишком много незавершённых проверок")
    limits = payload.limits or LimitsIn()
    job = AuditJob(
        public_id=new_public_id(),
        organization=membership.organization,
        created_by=request.user,
        profile_id=payload.profile_id,
        profile_version=payload.profile_version or "1.0.0",
        max_pages=max(1, min(limits.max_pages, 100)),
        max_depth=max(0, min(limits.max_depth, 6)),
        timeout_sec=max(30, min(limits.timeout_sec, 600)),
        mode=payload.mode or "crawl",
        fixture_id=payload.fixture_id or "",
    )
    if job.mode == "fixture":
        try:
            resolve_fixture_dir(job.fixture_id)
        except ValueError as exc:
            raise HttpError(400, "Некорректная фикстура") from exc
        job.target_url = f"fixture://{job.fixture_id}"
    elif settings.SITELOOM_DEMO:
        raise HttpError(400, "В демо-режиме доступны только фикстуры")
    else:
        try:
            job.target_url, _ = normalize_public_url(payload.target_url)
        except UrlPolicyError as exc:
            raise HttpError(400, str(exc)) from exc
    job.save()
    IdempotencyRecord.objects.create(
        organization=membership.organization, key=key, body_hash=digest, job=job
    )
    return api.create_response(
        request,
        {
            "audit_id": job.public_id,
            "status": job.status,
            "profile_id": job.profile_id,
            "profile_version": job.profile_version,
            "engine_version": job.engine_version,
            "created_at": job.created_at.isoformat(),
        },
        status=201,
    )


@api.get("/audits/{audit_id}")
def get_audit(request, audit_id: str):
    job = _job(request, audit_id)
    report = job.report or refresh_report(job)
    return {
        "audit_id": job.public_id,
        "status": job.status,
        "progress": {
            "pages_fetched": job.pages_fetched,
            "pages_failed": job.pages_failed,
            "pages_skipped_robots": job.pages_skipped_robots,
            "last_step": job.last_step,
            "max_pages": job.max_pages,
        },
        "report": report,
    }


@api.post("/audits/{audit_id}/cancel")
def cancel_audit(request, audit_id: str):
    membership = _org(request)
    if not can_run(membership.role):
        raise HttpError(403, "Недостаточно прав")
    job = _job(request, audit_id)
    if job.status in {"queued", "running"}:
        job.cancel_requested = True
        job.status = "canceling" if job.status == "running" else "canceled"
        job.save(update_fields=["cancel_requested", "status"])
    return {"audit_id": job.public_id, "status": job.status}


@api.get("/audits/{audit_id}/criteria")
def list_criteria(request, audit_id: str, status: str | None = None):
    job = _job(request, audit_id)
    rows = []
    decisions = decisions_map(job)
    for item in job.criteria.all():
        payload = dict(item.payload)
        payload["human_decision"] = decisions.get(item.criterion_id)
        if status and item.auto_status != status:
            continue
        rows.append(payload)
    return rows


@api.get("/audits/{audit_id}/criteria/{criterion_id}/evidence")
def criterion_evidence(request, audit_id: str, criterion_id: str):
    job = _job(request, audit_id)
    try:
        item = CriterionResult.objects.get(job=job, criterion_id=criterion_id)
    except CriterionResult.DoesNotExist as exc:
        raise HttpError(404, "Не найдено") from exc
    payload = dict(item.payload)
    payload["human_decision"] = decisions_map(job).get(criterion_id)
    return payload


@api.get("/audits/{audit_id}/snapshots/{snapshot_id}/download")
def download_snapshot(request, audit_id: str, snapshot_id: str):
    job = _job(request, audit_id)
    try:
        snap = Snapshot.objects.get(job=job, snapshot_id=snapshot_id)
    except Snapshot.DoesNotExist as exc:
        raise HttpError(404, "Не найдено") from exc
    from cabinet.storage import read_snapshot_bytes, snapshot_is_expired

    if snapshot_is_expired(snap):
        raise HttpError(404, "Не найдено")
    try:
        data = read_snapshot_bytes(snap)
    except (OSError, ValueError) as exc:
        raise HttpError(404, "Не найдено") from exc
    response = HttpResponse(data, content_type="application/octet-stream")
    response["Content-Disposition"] = f'attachment; filename="{snap.snapshot_id}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox"
    response["X-Snapshot-SHA256"] = snap.sha256
    return response


@api.put("/audits/{audit_id}/criteria/{criterion_id}/decision")
def put_decision(request, audit_id: str, criterion_id: str, payload: DecisionIn):
    membership = _org(request)
    if not can_decide(membership.role):
        raise HttpError(403, "Недостаточно прав")
    job = _job(request, audit_id)
    if not CriterionResult.objects.filter(job=job, criterion_id=criterion_id).exists():
        raise HttpError(404, "Не найдено")
    from audit_core.statuses import STATUSES

    rationale = (payload.rationale or "").strip()
    if payload.status not in STATUSES or len(rationale) < 8:
        raise HttpError(400, "Некорректное решение")
    current = ManualDecision.objects.filter(job=job, criterion_id=criterion_id).first()
    match = request.headers.get("If-Match")
    if current and match and match != f'"rev-{current.revision}"':
        raise HttpError(412, "Устаревшая ревизия")
    from cabinet.models import DecisionRevision

    if current:
        current.status = payload.status
        current.rationale = rationale
        current.author = request.user
        current.revision += 1
        current.save()
    else:
        current = ManualDecision.objects.create(
            job=job,
            criterion_id=criterion_id,
            status=payload.status,
            rationale=rationale,
            author=request.user,
            revision=1,
        )
    DecisionRevision.objects.create(
        decision=current,
        status=current.status,
        rationale=current.rationale,
        author=request.user,
        revision=current.revision,
    )
    refresh_report(job)
    return {"revision": current.revision, "status": current.status}


@api.get("/audits/{audit_id}/export")
def export_audit(request, audit_id: str, format: str = "json"):
    job = _job(request, audit_id)
    report = job.report or refresh_report(job)
    if format == "html":
        from reports.export import export_style_csp

        response = HttpResponse(export_html(report), content_type="text/html; charset=utf-8")
        response["Content-Security-Policy"] = export_style_csp()
        return response
    return HttpResponse(export_json(report), content_type="application/json; charset=utf-8")
