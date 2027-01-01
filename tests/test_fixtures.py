import json
from pathlib import Path

from cabinet.pipeline import evaluate_fixture
from reports.export import export_html, export_json


def test_at_least_twelve_fixtures_and_expected_statuses():
    root = Path("fixtures")
    cases = sorted(p for p in root.iterdir() if (p / "case.yaml").exists())
    assert len(cases) >= 12
    formats = set()
    statuses = set()
    for case_dir in cases:
        case, docs, result, report = evaluate_fixture(case_dir)
        got = {r.criterion_id: r.auto_assessment.status for r in result.criteria_results}
        for key, expected in case["expected"].items():
            assert got[key] == expected, f"{case['id']} {key}: {got[key]} != {expected}"
        for doc in docs:
            formats.add(doc.format)
            for item in result.criteria_results:
                statuses.add(item.auto_assessment.status)
                if item.auto_assessment.status in {"insufficient", "incomplete_coverage", "technical_error"}:
                    assert item.auto_assessment.abstention_reasons
                for obs in item.auto_assessment.supporting_observations + item.auto_assessment.contradicting_observations:
                    assert obs.snapshot_id
                    assert obs.url
                    assert obs.sha256
                    assert obs.quote
                    assert obs.locator.kind
        html = export_html(report)
        js = export_json(report)
        assert "Сводка для руководителя" in html
        assert case["profile_id"] in js
    assert {"HTML", "PDF", "XLSX"} <= formats
    assert {"confirmed", "contradicted", "insufficient", "not_applicable", "incomplete_coverage"} <= statuses


def test_repeat_run_is_byte_identical():
    root = Path("fixtures")
    for case_dir in sorted(p for p in root.iterdir() if (p / "case.yaml").exists()):
        first = json.dumps(evaluate_fixture(case_dir)[2].model_dump(), ensure_ascii=False, sort_keys=True)
        second = json.dumps(evaluate_fixture(case_dir)[2].model_dump(), ensure_ascii=False, sort_keys=True)
        assert first == second, case_dir.name
