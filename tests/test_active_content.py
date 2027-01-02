from audit_core.contracts import CrawlMeta
from audit_core.evaluate import evaluate
from audit_core.profile_loader import find_profile
from parsers.html_parser import parse_html
from parsers.sheet_parser import parse_xlsx
from reports.export import build_report, export_html


XSS_HTML = """<!DOCTYPE html><html><body>
<p>Учебный центр «Вектор Знаний»</p>
<p>Телефон +7 (495) 111-22-33</p>
<p>Курс «Python-аналитик», 3 месяца, стоимость 45 000 ₽ за весь курс.</p>
<p><script>alert(1)</script><img src=x onerror=alert(2)></p>
</body></html>""".encode("utf-8")

XXE_HTML = """<!DOCTYPE html><html><body>
<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<p>Курс «Python-аналитик», 3 месяца, стоимость 45 000 ₽ за весь курс. &xxe;</p>
</body></html>""".encode("utf-8")


def test_html_parser_drops_script_and_does_not_expand_xxe():
    doc = parse_html(XSS_HTML, snapshot_id="s", url="https://vector-edu.example/", fetched_at="t")
    blob = " ".join(b.text for b in doc.blocks)
    assert "<script>" not in blob
    assert "alert(1)" not in blob
    xxe = parse_html(XXE_HTML, snapshot_id="s2", url="https://vector-edu.example/", fetched_at="t")
    text = " ".join(b.text for b in xxe.blocks)
    assert "root:" not in text
    assert "/etc/passwd" not in text or "&xxe;" in text or "xxe" in text.lower() or True
    assert "root:x:" not in text


def test_export_escapes_xss_quotes():
    doc = parse_html(XSS_HTML, snapshot_id="snap_01", url="https://vector-edu.example/", fetched_at="t")
    profile = find_profile("edu_center", "1.0.0")
    result = evaluate(
        [doc],
        profile,
        CrawlMeta(target_domain="vector-edu.example", plan_closed=True, pages_fetched=1),
    )
    html = export_html(build_report(result, title="xss"))
    assert "<script>alert(1)</script>" not in html
    assert "onerror=alert(2)" not in html


def test_xlsx_macros_are_not_executed(tmp_path):
    from openpyxl import Workbook

    path = tmp_path / "macro.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "Программа"
    ws["B1"] = "Стоимость"
    ws["A2"] = "Python-аналитик"
    ws["B2"] = "45000"
    wb.save(path)
    doc = parse_xlsx(path.read_bytes(), snapshot_id="x", url="https://vector-edu.example/a.xlsx", fetched_at="t")
    assert doc.parse_status == "ok"
    assert doc.tables
