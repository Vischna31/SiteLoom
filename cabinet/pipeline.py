"""Сборка оценки из файлов фикстуры или сохранённых снимков."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

import yaml

from audit_core.contracts import CrawlMeta
from audit_core.evaluate import evaluate
from audit_core.profile_loader import find_profile
from parsers.runner import parse_isolated
from reports.export import build_report, export_html, export_json

ROOT = Path(__file__).resolve().parents[1]


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_fixture_case(case_dir: Path) -> dict:
    return yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))


def documents_from_fixture(case_dir: Path, case: dict, *, isolate: bool = False):
    docs = []
    for i, item in enumerate(case["documents"], 1):
        path = case_dir / item["file"]
        data = path.read_bytes()
        docs.append(
            parse_isolated(
                data,
                snapshot_id=f"snap_{i:02d}",
                url=item["url"],
                fetched_at="2027-01-01T18:10:00Z",
                content_type="",
                http_status=200,
                sha256=hashlib.sha256(data).hexdigest(),
                isolate=isolate,
            )
        )
    return docs


def evaluate_fixture(case_dir: Path, *, isolate: bool = False):
    case = load_fixture_case(case_dir)
    profile = find_profile(case["profile_id"], case.get("profile_version"))
    docs = documents_from_fixture(case_dir, case, isolate=isolate)
    crawl = CrawlMeta.model_validate(case["crawl_meta"])
    result = evaluate(docs, profile, crawl)
    report = build_report(result, audit_id=case["id"], target_url=case["documents"][0]["url"], title=f"Демо {case['id']}")
    return case, docs, result, report


def write_demo_report(case_id: str = "edu_01_confirmed", out_dir: Path | None = None) -> Path:
    case_dir = ROOT / "fixtures" / case_id
    _case, _docs, _result, report = evaluate_fixture(case_dir)
    dest = Path(out_dir or (ROOT / "var" / "demo"))
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"{case_id}.json").write_text(export_json(report), encoding="utf-8")
    html_path = dest / f"{case_id}.html"
    html_path.write_text(export_html(report), encoding="utf-8")
    return html_path
