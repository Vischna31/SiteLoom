"""Чистая библиотека оценки аудита: без сети, Django, глобальных путей и ML-весов."""

from audit_core.evaluate import evaluate
from audit_core.profile_loader import load_profile, validate_profile_file
from audit_core.versions import ENGINE_VERSION

__all__ = ["ENGINE_VERSION", "evaluate", "load_profile", "validate_profile_file"]
