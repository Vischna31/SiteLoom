"""Запуск парсера в подпроцессе с запасным внутрипроцессным путём для тестов."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from audit_core.contracts import ParsedDocument
from parsers.detect import parse_bytes


def parse_isolated(
    data: bytes,
    *,
    snapshot_id: str,
    url: str,
    fetched_at: str,
    content_type: str = "",
    http_status: int = 200,
    sha256: str | None = None,
    isolate: bool = True,
) -> ParsedDocument:
    if not isolate or os.environ.get("SITELOOM_PARSER_INLINE") == "1":
        return parse_bytes(
            data,
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            content_type=content_type,
            http_status=http_status,
            sha256=sha256,
        )
    meta = {
        "snapshot_id": snapshot_id,
        "url": url,
        "fetched_at": fetched_at,
        "content_type": content_type,
        "http_status": http_status,
        "sha256": sha256,
    }
    payload = json.dumps(meta, ensure_ascii=False).encode("utf-8") + b"\n" + data
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": os.environ.get("PYTHONPATH", os.getcwd()),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "parsers.worker"],
            input=payload,
            capture_output=True,
            timeout=25,
            env=env,
            cwd=os.getcwd(),
        )
    except subprocess.TimeoutExpired:
        return parse_bytes(
            data,
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            content_type=content_type,
            http_status=http_status,
            sha256=sha256,
        ).model_copy(update={"parse_status": "error", "issues": ["parser_timeout"]})
    if proc.returncode != 0:
        # Лимит AS иногда мешает старту интерпретатора — читаем воркером без изоляции, помечая issue.
        doc = parse_bytes(
            data,
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            content_type=content_type,
            http_status=http_status,
            sha256=sha256,
        )
        issues = list(doc.issues) + ["parser_subprocess_failed"]
        return doc.model_copy(update={"issues": issues})
    return ParsedDocument.model_validate_json(proc.stdout.decode("utf-8"))
