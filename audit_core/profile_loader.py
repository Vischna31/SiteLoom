"""Загрузка YAML-профилей, includes и автообнаружение каталога."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from audit_core.profile_schema import Profile

DEFAULT_PROFILES_DIR = Path(os.environ.get("PROFILES_DIR", Path(__file__).resolve().parents[1] / "profiles"))


def _read_yaml(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Профиль {path} должен быть объектом YAML")
    return data


def _merge_includes(data: dict, base_dir: Path, profiles_root: Path) -> dict:
    includes = list(data.get("includes") or [])
    merged_criteria = []
    merged_topics = dict((data.get("crawl_hints") or {}).get("topics") or {})
    for rel in includes:
        candidate = (base_dir / rel).resolve()
        if not candidate.exists():
            candidate = (profiles_root / rel).resolve()
        if not candidate.exists():
            raise FileNotFoundError(f"Не найден include: {rel}")
        included = _read_yaml(candidate)
        included = _merge_includes(included, candidate.parent, profiles_root)
        merged_criteria.extend(included.get("criteria") or [])
        topics = (included.get("crawl_hints") or {}).get("topics") or {}
        for key, value in topics.items():
            merged_topics.setdefault(key, value)
    own = list(data.get("criteria") or [])
    data = dict(data)
    data["criteria"] = merged_criteria + own
    hints = dict(data.get("crawl_hints") or {})
    hints["topics"] = merged_topics
    data["crawl_hints"] = hints
    data.pop("includes", None)
    return data


def load_profile_from_dict(data: dict, *, base_dir: Path | None = None, profiles_root: Path | None = None) -> Profile:
    root = Path(profiles_root or DEFAULT_PROFILES_DIR)
    base = Path(base_dir or root)
    merged = _merge_includes(dict(data), base, root)
    return Profile.model_validate(merged)


def load_profile(path: str | Path, *, profiles_root: str | Path | None = None) -> Profile:
    file_path = Path(path)
    root = Path(profiles_root or DEFAULT_PROFILES_DIR)
    data = _read_yaml(file_path)
    return load_profile_from_dict(data, base_dir=file_path.parent, profiles_root=root)


def validate_profile_file(path: str | Path) -> Profile:
    return load_profile(path)


def discover_profiles(profiles_dir: str | Path | None = None) -> list[Profile]:
    root = Path(profiles_dir or DEFAULT_PROFILES_DIR)
    found: list[Profile] = []
    if not root.exists():
        return found
    for file_path in sorted(root.glob("*/v*.yaml")):
        found.append(load_profile(file_path, profiles_root=root))
    return found


def find_profile(profile_id: str, profile_version: str | None = None, profiles_dir: str | Path | None = None) -> Profile:
    matches = [p for p in discover_profiles(profiles_dir) if p.profile_id == profile_id]
    if profile_version:
        matches = [p for p in matches if p.profile_version == profile_version]
    if not matches:
        raise FileNotFoundError(f"Профиль не найден: {profile_id} {profile_version or ''}".strip())
    matches.sort(key=lambda p: p.profile_version)
    return matches[-1]
