"""Изолированный разбор одного снимка: CPU/AS лимиты, без сети."""

from __future__ import annotations

import json
import sys

from parsers.detect import parse_bytes


def _limit_resources() -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (20, 22))
        # 1 ГиБ: pdfplumber/lxml держат заметный VM; 512 МиБ из DESIGN часто ломает импорт.
        as_limit = 1024 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (as_limit, as_limit))
    except Exception:
        pass


def main() -> int:
    _limit_resources()
    meta = json.loads(sys.stdin.buffer.readline().decode("utf-8"))
    data = sys.stdin.buffer.read()
    doc = parse_bytes(
        data,
        snapshot_id=meta["snapshot_id"],
        url=meta["url"],
        fetched_at=meta["fetched_at"],
        content_type=meta.get("content_type") or "",
        http_status=int(meta.get("http_status") or 200),
        sha256=meta.get("sha256"),
    )
    sys.stdout.write(doc.model_dump_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
