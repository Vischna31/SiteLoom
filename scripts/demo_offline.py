#!/usr/bin/env python3
"""Воспроизводимое офлайн-демо: все фикстуры, сверка статусов, HTML/JSON отчёты."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cabinet.pipeline import evaluate_fixture
from reports.export import export_html, export_json


def main() -> int:
    fixtures = ROOT / "fixtures"
    out = ROOT / "var" / "demo"
    out.mkdir(parents=True, exist_ok=True)
    failures = 0
    cases = sorted(p for p in fixtures.iterdir() if (p / "case.yaml").exists())
    if len(cases) < 12:
        print("Нужно не меньше 12 фикстур", file=sys.stderr)
        return 2
    for case_dir in cases:
        case, _docs, result, report = evaluate_fixture(case_dir)
        got = {row.criterion_id: row.auto_assessment.status for row in result.criteria_results}
        for key, expected in case["expected"].items():
            if got.get(key) != expected:
                print(f"FAIL {case['id']} {key}: {got.get(key)} != {expected}")
                failures += 1
        (out / f"{case['id']}.json").write_text(export_json(report), encoding="utf-8")
        (out / f"{case['id']}.html").write_text(export_html(report), encoding="utf-8")
        print(f"OK {case['id']}")
    print(f"Отчёты: {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
