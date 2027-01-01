"""CLI: проверка профиля, прогон фикстур, демо без сети."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from audit_core.evaluate import evaluate
from audit_core.profile_loader import discover_profiles, load_profile, validate_profile_file


def cmd_validate(path: str) -> int:
    profile = validate_profile_file(path)
    print(f"OK {profile.profile_id} {profile.profile_version} · критериев: {len(profile.criteria)}")
    return 0


def cmd_list() -> int:
    for profile in discover_profiles():
        print(f"{profile.profile_id}\t{profile.profile_version}\t{profile.title}")
    return 0


def cmd_evaluate_fixtures(fixtures_dir: str, profile_id: str | None) -> int:
    from cabinet.pipeline import evaluate_fixture

    root = Path(fixtures_dir)
    failures = 0
    ran = 0
    for case_dir in sorted(p for p in root.iterdir() if (p / "case.yaml").exists()):
        case, _docs, result, _report = evaluate_fixture(case_dir)
        if profile_id and case["profile_id"] != profile_id:
            continue
        ran += 1
        got = {row.criterion_id: row.auto_assessment.status for row in result.criteria_results}
        mismatches = {
            key: {"expected": expected, "got": got.get(key)}
            for key, expected in case.get("expected", {}).items()
            if got.get(key) != expected
        }
        payload = {
            "id": case["id"],
            "profile_id": case["profile_id"],
            "statuses": got,
            "ok": not mismatches,
            "mismatches": mismatches,
        }
        print(json.dumps(payload, ensure_ascii=False))
        if mismatches:
            failures += 1
    if ran == 0:
        print("Нет фикстур для прогона", file=sys.stderr)
        return 2
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audit_core")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_val = sub.add_parser("validate-profile")
    p_val.add_argument("path")
    sub.add_parser("list-profiles")
    p_eval = sub.add_parser("evaluate-json")
    p_eval.add_argument("input_json")
    p_eval.add_argument("profile_yaml")
    p_fix = sub.add_parser("evaluate-fixtures")
    p_fix.add_argument("fixtures_dir", nargs="?", default="fixtures")
    p_fix.add_argument("--profile", default=None)
    args = parser.parse_args(argv)
    if args.cmd == "validate-profile":
        return cmd_validate(args.path)
    if args.cmd == "list-profiles":
        return cmd_list()
    if args.cmd == "evaluate-json":
        payload = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        profile = load_profile(args.profile_yaml)
        result = evaluate(payload["snapshots"], profile, payload["crawl_meta"])
        json.dump(result.model_dump(), sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0
    if args.cmd == "evaluate-fixtures":
        return cmd_evaluate_fixtures(args.fixtures_dir, args.profile)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
