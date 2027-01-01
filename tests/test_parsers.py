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
