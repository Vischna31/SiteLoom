"""XLSX и CSV: листы, строки, диапазоны ячеек. Защита от zip-bomb."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import date, datetime
from zipfile import ZipFile

from audit_core.contracts import Block, Locator, ParsedDocument, Table
from audit_core.versions import PARSER_SHEET_VERSION

MAX_UNCOMPRESSED = 30_000_000
MAX_ZIP_FILES = 200
MAX_ROWS = 2500
MAX_COLS = 25
MAX_SHEETS = 5


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).split())


def _col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s or "A"


def _check_zip(data: bytes) -> None:
    with ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError("zip_files")
        if sum(item.file_size for item in infos) > MAX_UNCOMPRESSED:
            raise ValueError("zip_bomb")


def parse_xlsx(data: bytes, *, snapshot_id: str, url: str, fetched_at: str, sha256: str | None = None, http_status: int = 200) -> ParsedDocument:
    digest = sha256 or hashlib.sha256(data).hexdigest()
    issues: list[str] = []
    try:
        _check_zip(data)
        import openpyxl

        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except ValueError as exc:
        status = "error"
        return ParsedDocument(
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            format="XLSX",
            http_status=http_status,
            parse_status=status,
            parser_version=PARSER_SHEET_VERSION,
            issues=[str(exc)],
        )
    except Exception as exc:
        return ParsedDocument(
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            format="XLSX",
            http_status=http_status,
            parse_status="corrupted",
            parser_version=PARSER_SHEET_VERSION,
            issues=[f"xlsx: {exc}"],
        )
    blocks: list[Block] = []
    tables: list[Table] = []
    try:
        sheets = book.worksheets[:MAX_SHEETS]
        if len(book.worksheets) > MAX_SHEETS:
            issues.append("прочитаны первые 5 листов")
        for sheet in sheets:
            rows_raw = []
            for n, row in enumerate(sheet.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLS, values_only=True), 1):
                cells = [_text(v) for v in row]
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    rows_raw.append((n, cells))
            if not rows_raw:
                continue
            header_n, headers = rows_raw[0]
            body = []
            body_locs = []
            for n, cells in rows_raw[1:]:
                body.append(cells)
                last_col = _col_letter(max(1, len(cells)))
                loc = Locator(kind="sheet_cell", sheet=sheet.title, cell_range=f"A{n}:{last_col}{n}", row=n)
                body_locs.append(loc)
                blocks.append(Block(text=" | ".join(c for c in cells if c), locator=loc))
            tables.append(
                Table(
                    headers=headers,
                    rows=body,
                    locator=Locator(kind="sheet_cell", sheet=sheet.title, cell_range=f"A{header_n}:{_col_letter(len(headers))}{header_n}"),
                    sheet=sheet.title,
                    row_locators=body_locs,
                )
            )
            blocks.insert(
                0,
                Block(
                    text=" | ".join(headers),
                    locator=Locator(kind="sheet_cell", sheet=sheet.title, cell_range=f"A{header_n}"),
                    is_heading=True,
                ),
            )
    finally:
        book.close()
    return ParsedDocument(
        snapshot_id=snapshot_id,
        url=url,
        fetched_at=fetched_at,
        sha256=digest,
        format="XLSX",
        http_status=http_status,
        parse_status="ok" if tables or blocks else "error",
        parser_version=PARSER_SHEET_VERSION,
        blocks=blocks,
        tables=tables,
        issues=issues,
    )


def parse_csv(data: bytes, *, snapshot_id: str, url: str, fetched_at: str, sha256: str | None = None, http_status: int = 200) -> ParsedDocument:
    digest = sha256 or hashlib.sha256(data).hexdigest()
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = data.decode("utf-8", "replace")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = []
    for i, row in enumerate(reader, 1):
        if i > MAX_ROWS:
            break
        cells = [" ".join(c.split()) for c in row[:MAX_COLS]]
        if any(cells):
            rows.append((i, cells))
    if not rows:
        return ParsedDocument(
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            format="CSV",
            http_status=http_status,
            parse_status="error",
            parser_version=PARSER_SHEET_VERSION,
            issues=["пустой CSV"],
        )
    header_n, headers = rows[0]
    body = []
    body_locs = []
    blocks = [
        Block(
            text=" | ".join(headers),
            locator=Locator(kind="csv_cell", cell_range=f"A{header_n}", row=header_n),
            is_heading=True,
        )
    ]
    for n, cells in rows[1:]:
        body.append(cells)
        loc = Locator(kind="csv_cell", cell_range=f"A{n}:{_col_letter(len(cells))}{n}", row=n)
        body_locs.append(loc)
        blocks.append(Block(text=" | ".join(c for c in cells if c), locator=loc))
    table = Table(
        headers=headers,
        rows=body,
        locator=Locator(kind="csv_cell", cell_range=f"A{header_n}", row=header_n),
        row_locators=body_locs,
    )
    return ParsedDocument(
        snapshot_id=snapshot_id,
        url=url,
        fetched_at=fetched_at,
        sha256=digest,
        format="CSV",
        http_status=http_status,
        parse_status="ok",
        parser_version=PARSER_SHEET_VERSION,
        blocks=blocks,
        tables=[table],
    )
