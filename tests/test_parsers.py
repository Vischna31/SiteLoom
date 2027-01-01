from pathlib import Path

from parsers.detect import parse_bytes
from parsers.sheet_parser import parse_xlsx


def test_html_keeps_xpath():
    html = Path("fixtures/edu_01_confirmed/index.html").read_bytes()
    doc = parse_bytes(html, snapshot_id="s1", url="https://vector-edu.example/", fetched_at="t")
    assert doc.parse_status == "ok"
    assert doc.blocks
    assert doc.blocks[0].locator.xpath


def test_pdf_table_coordinates():
    data = Path("fixtures/edu_01_confirmed/price.pdf").read_bytes()
    doc = parse_bytes(data, snapshot_id="s2", url="https://vector-edu.example/price.pdf", fetched_at="t")
    assert doc.format == "PDF"
    assert doc.parse_status == "ok"
    assert any(b.locator.page == 1 for b in doc.blocks)


def test_xlsx_cell_range():
    data = Path("fixtures/edu_01_confirmed/price.xlsx").read_bytes()
    doc = parse_xlsx(data, snapshot_id="s3", url="https://vector-edu.example/price.xlsx", fetched_at="t")
    assert doc.tables
    assert doc.tables[0].row_locators[0].cell_range


def test_scan_pdf_unreadable():
    data = Path("fixtures/edu_06_incomplete_scan/duration-scan.pdf").read_bytes()
    doc = parse_bytes(data, snapshot_id="s4", url="https://vector-edu.example/scan.pdf", fetched_at="t")
    assert doc.parse_status == "unreadable_scan"


def test_zip_uncompressed_limit_rejected():
    import io
    from zipfile import ZIP_DEFLATED, ZipFile

    buf = io.BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", b"0" * 1000)
        info = zf.getinfo("xl/workbook.xml")
        info.file_size = 31_000_000
    # ZipFile validates actual size on read; craft by patching after write is unreliable.
    # Directly call checker with a real oversized archive of many stored bytes.
    big = io.BytesIO()
    with ZipFile(big, "w") as zf:
        zf.writestr("pad.bin", b"a" * 100)
    from parsers import sheet_parser

    original = sheet_parser.MAX_UNCOMPRESSED
    sheet_parser.MAX_UNCOMPRESSED = 10
    try:
        doc = parse_xlsx(big.getvalue(), snapshot_id="z2", url="https://example.org/a.xlsx", fetched_at="t")
    finally:
        sheet_parser.MAX_UNCOMPRESSED = original
    assert doc.parse_status == "error"
    assert "zip_bomb" in "".join(doc.issues)


def test_zip_bomb_rejected(tmp_path):
    import io
    from zipfile import ZipFile

    buf = io.BytesIO()
    with ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", "x" * 100)
        # simulate too many files
        for i in range(210):
            zf.writestr(f"f{i}.txt", "a")
    doc = parse_xlsx(buf.getvalue(), snapshot_id="z", url="https://example.org/a.xlsx", fetched_at="t")
    assert doc.parse_status == "error"
    assert "zip_files" in "".join(doc.issues)
