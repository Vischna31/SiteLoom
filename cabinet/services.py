from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from audit_core.contracts import CrawlMeta
from audit_core.evaluate import evaluate
from audit_core.profile_loader import find_profile
from audit_core.versions import ENGINE_VERSION
from cabinet.models import AuditJob, CriterionResult, Snapshot
from cabinet.pipeline import documents_from_fixture, load_fixture_case
from cabinet.storage import snapshot_expiry, write_snapshot_bytes
from crawler.crawl import CrawlLimits, crawl_site
from crawler.url_policy import normalize_public_url
from parsers.runner import parse_isolated
from reports.export import build_report


FIXTURE_ID_RE = re.compile(r"^[a-z0-9_]{1,80}$")
MAX_ACTIVE_JOBS = 5


def new_public_id() -> str:
    return "aud_" + uuid.uuid4().hex[:10]


def resolve_fixture_dir(fixture_id: str) -> Path:
    if not FIXTURE_ID_RE.fullmatch(fixture_id or ""):
        raise ValueError("bad_fixture")
    root = Path(settings.FIXTURES_DIR).resolve()
    case_dir = (root / fixture_id).resolve()
    if root not in case_dir.parents and case_dir != root:
        raise ValueError("bad_fixture")
    if not (case_dir / "case.yaml").is_file():
        raise ValueError("bad_fixture")
    return case_dir


def active_job_count(org) -> int:
    return AuditJob.objects.filter(organization=org, status__in=["queued", "running", "canceling"]).count()


def job_for_org(org, public_id: str) -> AuditJob:
    return AuditJob.objects.get(organization=org, public_id=public_id)


def decisions_map(job: AuditJob) -> dict:
    out = {}
    for item in job.decisions.select_related("author"):
        out[item.criterion_id] = {
            "status": item.status,
            "author_id": item.author.username if item.author else "",
            "decided_at": item.decided_at.isoformat(),
            "rationale": item.rationale,
            "revision": item.revision,
        }
    return out


def refresh_report(job: AuditJob) -> dict:
    if not job.evaluation:
        return {}
    report = build_report(
        job.evaluation,
        audit_id=job.public_id,
        target_url=job.target_url,
        title=f"Аудит {job.public_id}",
        human_decisions=decisions_map(job),
    )
    job.report = report
    job.save(update_fields=["report"])
    return report


def _store_snapshot(job: AuditJob, snapshot_id: str, url: str, data: bytes, content_type: str, http_status: int, fetched_at: str) -> Snapshot:
    path, digest = write_snapshot_bytes(job.public_id, snapshot_id, data)
    parsed = parse_isolated(
        data,
        snapshot_id=snapshot_id,
        url=url,
        fetched_at=fetched_at,
        content_type=content_type,
        http_status=http_status,
        sha256=digest,
        isolate=settings.PARSER_ISOLATE,
    )
    return Snapshot.objects.create(
        job=job,
        snapshot_id=snapshot_id,
        url=url,
        sha256=digest,
        format=parsed.format,
        http_status=http_status,
        parse_status=parsed.parse_status,
        parser_version=parsed.parser_version,
        content_type=content_type,
        storage_path=str(path),
        fetched_at=fetched_at,
        parsed=parsed.model_dump(),
        expires_at=snapshot_expiry(),
    )


def _finalize(job: AuditJob, documents, crawl_meta: dict) -> None:
    profile = find_profile(job.profile_id, job.profile_version, settings.PROFILES_DIR)
    result = evaluate(documents, profile, CrawlMeta.model_validate(crawl_meta))
    job.evaluation = result.model_dump()
    job.crawl_meta = crawl_meta
    CriterionResult.objects.filter(job=job).delete()
    for item in result.criteria_results:
        CriterionResult.objects.create(
            job=job,
            criterion_id=item.criterion_id,
            title=item.title,
            auto_status=item.auto_assessment.status,
            payload=item.model_dump(),
        )
    gaps = result.coverage.coverage_gaps or result.denominators.incomplete_coverage
    job.status = "completed_with_gaps" if gaps else "completed"
    job.finished_at = timezone.now()
    job.save()
    refresh_report(job)


def run_job(job_id: int) -> None:
    job = AuditJob.objects.get(pk=job_id)
    if job.cancel_requested:
        job.status = "canceled"
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "finished_at"])
        return
    job.status = "running"
    job.started_at = timezone.now()
    job.save(update_fields=["status", "started_at"])
    try:
        if settings.SITELOOM_DEMO and job.mode != "fixture":
            job.status = "failed"
            job.error_detail = "В демо-режиме доступны только фикстуры"
            job.finished_at = timezone.now()
            job.save(update_fields=["status", "error_detail", "finished_at"])
            return
        if job.mode == "fixture":
            case_dir = resolve_fixture_dir(job.fixture_id)
            case = load_fixture_case(case_dir)
            documents = []
            for i, item in enumerate(case["documents"], 1):
                data = (case_dir / item["file"]).read_bytes()
                snap = _store_snapshot(
                    job,
                    f"snap_{i:02d}",
                    item["url"],
                    data,
                    "",
                    200,
                    "2027-01-01T18:10:00Z",
                )
                documents.append(snap.parsed)
                job.pages_fetched = i
                job.last_step = f"{item['url']} · разобран фикстурный снимок"
                job.save(update_fields=["pages_fetched", "last_step"])
                job.refresh_from_db(fields=["cancel_requested"])
                if job.cancel_requested:
                    job.status = "canceled"
                    job.finished_at = timezone.now()
                    job.save(update_fields=["status", "finished_at"])
                    return
            crawl_meta = dict(case["crawl_meta"])
            job.target_url = case["documents"][0]["url"]
            job.save(update_fields=["target_url"])
            _finalize(job, documents, crawl_meta)
            return

        start, domain = normalize_public_url(job.target_url)
        profile = find_profile(job.profile_id, job.profile_version, settings.PROFILES_DIR)

        def cancelled():
            job.refresh_from_db(fields=["cancel_requested"])
            return job.cancel_requested

        def progress(result):
            job.pages_fetched = len(result.pages)
            job.pages_failed = len(result.failed)
            job.pages_skipped_robots = len(result.skipped_robots)
            job.last_step = result.last_step
            job.save(update_fields=["pages_fetched", "pages_failed", "pages_skipped_robots", "last_step"])

        limits = CrawlLimits(
            max_pages=min(job.max_pages, 100),
            max_depth=job.max_depth,
            timeout_sec=min(job.timeout_sec, 600),
            respect_robots=job.respect_robots,
        )
        crawled = crawl_site(start, profile, limits, cancel_flag=cancelled, on_progress=progress)
        documents = []
        for i, page in enumerate(crawled.pages, 1):
            snap = _store_snapshot(
                job,
                f"snap_{i:02d}",
                page.url,
                page.body,
                page.content_type,
                page.http_status,
                page.fetched_at,
            )
            documents.append(snap.parsed)
        crawl_meta = dict(
            target_domain=domain,
            plan_closed=crawled.plan_closed and not crawled.cancelled,
            pages_fetched=len(crawled.pages),
            pages_failed=len(crawled.failed),
            pages_skipped_robots=len(crawled.skipped_robots),
            limits_hit=crawled.limits_hit,
            coverage_gaps=[f"{x['url']}: {x['error']}" for x in crawled.failed]
            + [f"robots: {u}" for u in crawled.skipped_robots],
        )
        if crawled.cancelled:
            job.status = "canceled"
            job.finished_at = timezone.now()
            job.crawl_meta = crawl_meta
            job.save()
            return
        _finalize(job, documents, crawl_meta)
    except Exception as exc:
        job.status = "failed"
        job.error_detail = str(exc)[:500]
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "error_detail", "finished_at"])


def body_hash(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
