"""Текстовые PDF: страницы, таблицы, координаты. Сканы без OCR → unreadable_scan."""

from __future__ import annotations

import hashlib
import io
import re

from audit_core.contracts import Block, Locator, ParsedDocument, Table
from audit_core.versions import PARSER_PDF_VERSION

MEANINGFUL = re.compile(r"[A-Za-zА-Яа-яЁё0-9]")


def parse_pdf(data: bytes, *, snapshot_id: str, url: str, fetched_at: str, sha256: str | None = None, http_status: int = 200) -> ParsedDocument:
    digest = sha256 or hashlib.sha256(data).hexdigest()
    issues: list[str] = []
    blocks: list[Block] = []
    tables: list[Table] = []
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return ParsedDocument(
                    snapshot_id=snapshot_id,
                    url=url,
                    fetched_at=fetched_at,
                    sha256=digest,
                    format="PDF",
                    http_status=http_status,
                    parse_status="encrypted",
                    parser_version=PARSER_PDF_VERSION,
                    issues=["encrypted"],
                )
    except Exception as exc:
        return ParsedDocument(
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            format="PDF",
            http_status=http_status,
            parse_status="corrupted",
            parser_version=PARSER_PDF_VERSION,
            issues=[f"pdf_open: {exc}"],
        )

    try:
        import pdfplumber
    except Exception as exc:
        return ParsedDocument(
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            format="PDF",
            http_status=http_status,
            parse_status="error",
            parser_version=PARSER_PDF_VERSION,
            issues=[str(exc)],
        )

    scan_pages = 0
    text_pages = 0
    try:
        with pdfplumber.open(io.BytesIO(data)) as doc:
            total = len(doc.pages)
            for i, page in enumerate(doc.pages[:60], 1):
                text = page.extract_text() or ""
                ntext = len(MEANINGFUL.findall(text))
                images = page.images or []
                scanned = ntext < 30 and (bool(images) or ntext == 0)
                if scanned:
                    scan_pages += 1
                    issues.append(f"стр. {i}: нет текстового слоя")
                    page.close()
                    continue
                text_pages += 1
                blocks.append(
                    Block(
                        text=" ".join(text.split()),
                        locator=Locator(kind="pdf_page", page=i),
                    )
                )
                pipe_rows = []
                for line in text.splitlines():
                    if "|" in line:
                        cells = [" ".join(c.split()) for c in line.split("|")]
                        if len(cells) >= 2 and any(cells):
                            pipe_rows.append(cells)
                if len(pipe_rows) >= 2:
                    headers = pipe_rows[0]
                    body = pipe_rows[1:]
                    tables.append(
                        Table(
                            headers=headers,
                            rows=body,
                            locator=Locator(kind="pdf_table", page=i, row=0),
                            row_locators=[
                                Locator(kind="pdf_table", page=i, row=r_i)
                                for r_i, _ in enumerate(body, 1)
                            ],
                        )
                    )
                try:
                    extracted = page.extract_tables() or []
                except Exception:
                    extracted = []
                for t_idx, raw in enumerate(extracted, 1):
                    rows = [[" ".join((c or "").split()) for c in row] for row in raw if row]
                    rows = [r for r in rows if any(r)]
                    if len(rows) < 2:
                        continue
                    headers = rows[0]
                    body = rows[1:]
                    row_locs = [
                        Locator(kind="pdf_table", page=i, row=r_i)
                        for r_i, _ in enumerate(body, 1)
                    ]
                    tables.append(
                        Table(
                            headers=headers,
                            rows=body,
                            locator=Locator(kind="pdf_table", page=i, row=0),
                            row_locators=row_locs,
                        )
                    )
                    for r_i, row in enumerate(body, 1):
                        blocks.append(
                            Block(
                                text=" | ".join(row),
                                locator=Locator(kind="pdf_table", page=i, row=r_i),
                            )
                        )
                page.close()
            if total > 60:
                issues.append("лимит 60 страниц PDF")
    except Exception as exc:
        return ParsedDocument(
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            format="PDF",
            http_status=http_status,
            parse_status="corrupted",
            parser_version=PARSER_PDF_VERSION,
            issues=[f"pdf_read: {exc}"],
        )

    if text_pages == 0 and scan_pages:
        status = "unreadable_scan"
    elif text_pages == 0:
        status = "unreadable_scan"
        issues.append("PDF без извлекаемого текста")
    else:
        status = "ok"
    return ParsedDocument(
        snapshot_id=snapshot_id,
        url=url,
        fetched_at=fetched_at,
        sha256=digest,
        format="PDF",
        http_status=http_status,
        parse_status=status,
        parser_version=PARSER_PDF_VERSION,
        blocks=blocks,
        tables=tables,
        issues=issues,
    )
