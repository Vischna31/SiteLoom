import json
import socket
import subprocess
import sys
from pathlib import Path

from audit_core.contracts import CrawlMeta, ParsedDocument
from audit_core.evaluate import evaluate
from audit_core.profile_loader import find_profile
from cabinet.pipeline import documents_from_fixture, load_fixture_case


def test_cli_evaluate_fixtures():
    proc = subprocess.run(
        [sys.executable, "-m", "audit_core.cli", "evaluate-fixtures", "fixtures"],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).resolve().parents[1]),
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(lines) >= 12
    assert all(item["ok"] for item in lines)


def test_cli_lists_third_profile():
    proc = subprocess.run(
        [sys.executable, "-m", "audit_core.cli", "list-profiles"],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).resolve().parents[1]),
    )
    assert proc.returncode == 0
    assert "housing_demo" in proc.stdout


def test_evaluate_makes_no_network_calls(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("network call from audit_core")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket, "getaddrinfo", boom)
    case_dir = Path("fixtures/edu_01_confirmed")
    case = load_fixture_case(case_dir)
    docs = documents_from_fixture(case_dir, case, isolate=False)
    profile = find_profile(case["profile_id"], case["profile_version"])
    result = evaluate(docs, profile, CrawlMeta.model_validate(case["crawl_meta"]))
    assert result.criteria_results


def test_third_profile_runs_without_code_changes():
    profile = find_profile("housing_demo", "1.0.0")
    doc = ParsedDocument(
        snapshot_id="snap_01",
        url="https://uk-demo.example/",
        fetched_at="2027-01-01T00:00:00Z",
        sha256="abc",
        format="HTML",
        parser_version="html-1.0.0",
        blocks=[
            {
                "text": "ООО «Северный квартал» телефон +7 (495) 000-11-22. Приём посетителей 10:00-18:00.",
                "locator": {"kind": "html_xpath", "xpath": "/html/body/p[1]"},
            }
        ],
    )
    result = evaluate(
        [doc],
        profile,
        CrawlMeta(target_domain="uk-demo.example", plan_closed=True, pages_fetched=1),
    )
    statuses = {row.criterion_id: row.auto_assessment.status for row in result.criteria_results}
    assert "HOUSING_OFFICE_HOURS" in statuses
    assert statuses["HOUSING_OFFICE_HOURS"] == "confirmed"
