"""CLI: проверка профиля, прогон фикстур, демо без сети."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from audit_core.evaluate import evaluate
from audit_core.profile_loader import discover_profiles, load_profile, validate_profile_file
from audit_core.versions import ENGINE_VERSION


def cmd_validate(path: str) -> int:
    profile = validate_profile_file(path)
    print(f"OK {profile.profile_id} {profile.profile_version} · критериев: {len(profile.criteria)}")
    return 0


def cmd_list() -> int:
    for profile in discover_profiles():
        print(f"{profile.profile_id}\t{profile.profile_version}\t{profile.title}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audit_core")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_val = sub.add_parser("validate-profile")
    p_val.add_argument("path")
    sub.add_parser("list-profiles")
    p_eval = sub.add_parser("evaluate-json")
    p_eval.add_argument("input_json")
    p_eval.add_argument("profile_yaml")
    args = parser.parse_args(argv)
    if args.cmd == "validate-profile":
        return cmd_validate(args.path)
    if args.cmd == "list-profiles":
        return cmd_list()
    if args.cmd == "evaluate-json":
        payload = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        profile = load_profile(args.profile_yaml)
        result = evaluate(payload["snapshots"], profile, payload["crawl_meta"])
        json.dump(result.model_dump(), sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
