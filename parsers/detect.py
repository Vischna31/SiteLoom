"""Определение формата и вызов нужного парсера."""

from __future__ import annotations

import hashlib

from audit_core.contracts import ParsedDocument
from parsers.html_parser import parse_html
from parsers.pdf_parser import parse_pdf
from parsers.sheet_parser import parse_csv, parse_xlsx


def detect_format(data: bytes, content_type: str = "", url: str = "") -> str:
    ct = (content_type or "").lower()
    path = (url or "").lower()
    if data.startswith(b"%PDF") or "pdf" in ct or path.endswith(".pdf"):
        return "PDF"
    if data.startswith(b"PK") or "spreadsheet" in ct or path.endswith(".xlsx"):
        return "XLSX"
    if path.endswith(".csv") or "csv" in ct:
        return "CSV"
    if "html" in ct or b"<html" in data[:2000].lower() or b"<!doctype html" in data[:2000].lower():
        return "HTML"
    if path.endswith(".htm") or path.endswith(".html") or path.endswith("/"):
        return "HTML"
    # CSV heuristic
    if b"," in data[:200] or b";" in data[:200]:
        try:
            data[:200].decode("utf-8")
            return "CSV"
        except UnicodeDecodeError:
            pass
    return "HTML"


def parse_bytes(
    data: bytes,
    *,
    snapshot_id: str,
    url: str,
    fetched_at: str,
    content_type: str = "",
    http_status: int = 200,
    sha256: str | None = None,
) -> ParsedDocument:
    digest = sha256 or hashlib.sha256(data).hexdigest()
    kind = detect_format(data, content_type, url)
    kwargs = dict(
        snapshot_id=snapshot_id,
        url=url,
        fetched_at=fetched_at,
        sha256=digest,
        http_status=http_status,
    )
    if kind == "PDF":
        return parse_pdf(data, **kwargs)
    if kind == "XLSX":
        return parse_xlsx(data, **kwargs)
    if kind == "CSV":
        return parse_csv(data, **kwargs)
    return parse_html(data, **kwargs)
