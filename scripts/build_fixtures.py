#!/usr/bin/env python3
"""Собрать синтетические HTML/PDF/XLSX фикстуры для двух демо-профилей."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import yaml
from openpyxl import Workbook
from PIL import Image as PILImage
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
pdfmetrics.registerFont(TTFont("DejaVu", FONT))


def write_pdf(path: Path, lines: list[str], table: list[list[str]] | None = None) -> None:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("DejaVu", 11)
    y = 800
    for line in lines:
        c.drawString(40, y, line[:110])
        y -= 16
    if table:
        y -= 10
        for row in table:
            c.drawString(40, y, " | ".join(row)[:110])
            y -= 16
    c.save()
    path.write_bytes(buf.getvalue())


def write_scan_pdf(path: Path) -> None:
    img_path = path.with_suffix(".png")
    PILImage.new("RGB", (400, 200), (240, 240, 240)).save(img_path)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawImage(str(img_path), 40, 500, width=400, height=200)
    c.save()
    path.write_bytes(buf.getvalue())
    img_path.unlink(missing_ok=True)


def write_xlsx(path: Path, headers: list[str], rows: list[list[str]], sheet="Тарифы") -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(headers)
    for row in rows:
        ws.append(row)
    wb.save(path)


def write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)


def dump_case(folder: Path, case: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "case.yaml").write_text(yaml.safe_dump(case, allow_unicode=True, sort_keys=False), encoding="utf-8")


def html_page(title: str, body: str) -> str:
    return (
        "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>"
        + title
        + "</title></head><body>"
        + body
        + "</body></html>"
    )


def edu_header() -> str:
    return (
        "<header><p>Учебный центр «Вектор Знаний»</p>"
        "<p>Телефон: +7 (495) 111-22-33, email: info@vector-edu.example</p></header>"
    )


def shop_header() -> str:
    return (
        "<header><p>Магазин «Северный Дом»</p>"
        "<p>Телефон: +7 (812) 555-01-02, email: shop@severny-dom.example</p></header>"
    )


def build() -> None:
    # --- edu ---
    f = FIX / "edu_01_confirmed"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page(
            "Вектор Знаний",
            edu_header()
            + "<main><h1>Программы обучения</h1>"
            + "<p>Курс «Python-аналитик», 3 месяца, стоимость 45 000 ₽ за весь курс.</p>"
            + "<p><a href='https://vector-edu.example/price.xlsx'>Прайс XLSX</a></p>"
            + "</main>",
        ),
        encoding="utf-8",
    )
    write_pdf(
        f / "price.pdf",
        [
            "Учебный центр «Вектор Знаний»",
            "Прайс от 01.01.2027",
            "Курс «Python-аналитик», 3 месяца, стоимость 45 000 ₽ за весь курс.",
        ],
        [["Программа", "Срок", "Стоимость"], ["Python-аналитик", "3 месяца", "45 000 ₽"]],
    )
    write_xlsx(
        f / "price.xlsx",
        ["Программа", "Срок", "Стоимость"],
        [["Python-аналитик", "3 месяца", "45 000 ₽"]],
    )
    dump_case(
        f,
        dict(
            id="edu_01_confirmed",
            profile_id="edu_center",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="vector-edu.example", plan_closed=True, pages_fetched=3, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="index.html", url="https://vector-edu.example/", format="HTML"),
                dict(file="price.pdf", url="https://vector-edu.example/price.pdf", format="PDF"),
                dict(file="price.xlsx", url="https://vector-edu.example/price.xlsx", format="XLSX"),
            ],
            expected=dict(EDU_PROGRAM="confirmed", EDU_DURATION="confirmed", EDU_PRICE="confirmed", COMMON_ORG_CONTACTS="confirmed"),
        ),
    )

    f = FIX / "edu_02_contradicted"
    f.mkdir(parents=True, exist_ok=True)
    (f / "course.html").write_text(
        html_page(
            "Курс",
            edu_header() + "<main><p>Курс «Python-аналитик», 3 месяца, стоимость 45 000 ₽ за весь курс.</p></main>",
        ),
        encoding="utf-8",
    )
    write_pdf(
        f / "price.pdf",
        [
            "Прайс учебного центра",
            "Курс «Python-аналитик», 3 месяца, стоимость 52 000 ₽ за весь курс.",
        ],
        [["Программа", "Срок", "Стоимость"], ["Python-аналитик", "3 месяца", "52 000 ₽"]],
    )
    dump_case(
        f,
        dict(
            id="edu_02_contradicted",
            profile_id="edu_center",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="vector-edu.example", plan_closed=True, pages_fetched=2, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="course.html", url="https://vector-edu.example/courses/python", format="HTML"),
                dict(file="price.pdf", url="https://vector-edu.example/docs/price-2027.pdf", format="PDF"),
            ],
            expected=dict(EDU_PRICE="contradicted", EDU_PROGRAM="confirmed"),
        ),
    )

    f = FIX / "edu_03_insufficient"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page(
            "Пустые заголовки",
            edu_header()
            + "<main><h2>Образовательные программы</h2><h2>Продолжительность курса</h2>"
            + "<h2>Стоимость обучения</h2><p>Подробности появятся позже.</p></main>",
        ),
        encoding="utf-8",
    )
    dump_case(
        f,
        dict(
            id="edu_03_insufficient",
            profile_id="edu_center",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="vector-edu.example", plan_closed=True, pages_fetched=1, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[dict(file="index.html", url="https://vector-edu.example/", format="HTML")],
            expected=dict(EDU_PROGRAM="insufficient", EDU_PRICE="insufficient"),
        ),
    )

    f = FIX / "edu_04_compatible_prices"
    f.mkdir(parents=True, exist_ok=True)
    (f / "course.html").write_text(
        html_page(
            "Совместимые цены",
            edu_header()
            + "<main><p>Курс «Python-аналитик», 3 месяца.</p>"
            + "<p>Стоимость 15 000 ₽ в месяц.</p>"
            + "<p>Курс «Python-аналитик», 3 месяца, стоимость 45 000 ₽ за весь курс.</p></main>",
        ),
        encoding="utf-8",
    )
    dump_case(
        f,
        dict(
            id="edu_04_compatible_prices",
            profile_id="edu_center",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="vector-edu.example", plan_closed=True, pages_fetched=1, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[dict(file="course.html", url="https://vector-edu.example/courses/python", format="HTML")],
            expected=dict(EDU_PRICE="confirmed", EDU_PROGRAM="confirmed"),
        ),
    )

    f = FIX / "edu_05_not_applicable"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page(
            "Бесплатно",
            edu_header()
            + "<main><p>Курс «Цифровая грамотность», 2 месяца.</p>"
            + "<p>Все программы бесплатные, обучение бесплатное для слушателей.</p></main>",
        ),
        encoding="utf-8",
    )
    dump_case(
        f,
        dict(
            id="edu_05_not_applicable",
            profile_id="edu_center",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="vector-edu.example", plan_closed=True, pages_fetched=1, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[dict(file="index.html", url="https://vector-edu.example/", format="HTML")],
            expected=dict(EDU_PRICE="not_applicable", EDU_PROGRAM="confirmed"),
        ),
    )

    f = FIX / "edu_06_incomplete_scan"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page(
            "Скан",
            edu_header() + "<main><p>Курс «Python-аналитик».</p><p>Срок обучения указан в PDF.</p></main>",
        ),
        encoding="utf-8",
    )
    write_scan_pdf(f / "duration-scan.pdf")
    dump_case(
        f,
        dict(
            id="edu_06_incomplete_scan",
            profile_id="edu_center",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="vector-edu.example", plan_closed=True, pages_fetched=2, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="index.html", url="https://vector-edu.example/", format="HTML"),
                dict(file="duration-scan.pdf", url="https://vector-edu.example/duration-scan.pdf", format="PDF"),
            ],
            expected=dict(EDU_DURATION="incomplete_coverage", EDU_PROGRAM="confirmed"),
        ),
    )

    f = FIX / "edu_07_technical_error"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page("Контакты", edu_header() + "<main><p>Курс «Python-аналитик», 3 месяца.</p></main>"),
        encoding="utf-8",
    )
    (f / "broken.pdf").write_bytes(b"%PDF-1.4\n% broken fixture without xref")
    dump_case(
        f,
        dict(
            id="edu_07_technical_error",
            profile_id="edu_center",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="vector-edu.example", plan_closed=True, pages_fetched=2, pages_failed=1, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="index.html", url="https://vector-edu.example/", format="HTML"),
                dict(file="broken.pdf", url="https://vector-edu.example/price.pdf", format="PDF"),
            ],
            expected=dict(EDU_PROGRAM="confirmed"),
        ),
    )

    # --- shop ---
    f = FIX / "shop_01_confirmed"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page(
            "Северный Дом",
            shop_header()
            + "<main><h1>Доставка и возврат</h1>"
            + "<p>Срок доставки 3 дня, курьер или пункт выдачи.</p>"
            + "<p>Доставка по Москве 300 ₽, доставка по России 700 ₽.</p>"
            + "<p>Возврат товара надлежащего качества в течение 14 дней. Заявление на email shop@severny-dom.example. Деньги возвращаем тем же способом.</p>"
            + "</main>",
        ),
        encoding="utf-8",
    )
    write_xlsx(
        f / "delivery.xlsx",
        ["Зона", "Стоимость"],
        [["по Москве", "300 ₽"], ["по России", "700 ₽"]],
        sheet="Доставка",
    )
    write_csv(
        f / "delivery.csv",
        ["Зона", "Стоимость"],
        [["по Москве", "300 ₽"], ["по России", "700 ₽"]],
    )
    dump_case(
        f,
        dict(
            id="shop_01_confirmed",
            profile_id="ecommerce",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="severny-dom.example", plan_closed=True, pages_fetched=3, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="index.html", url="https://severny-dom.example/", format="HTML"),
                dict(file="delivery.xlsx", url="https://severny-dom.example/delivery.xlsx", format="XLSX"),
                dict(file="delivery.csv", url="https://severny-dom.example/delivery.csv", format="CSV"),
            ],
            expected=dict(
                SHOP_DELIVERY_TERMS="confirmed",
                SHOP_DELIVERY_COST="confirmed",
                SHOP_RETURN_POLICY="confirmed",
                COMMON_ORG_CONTACTS="confirmed",
            ),
        ),
    )

    f = FIX / "shop_02_contradicted"
    f.mkdir(parents=True, exist_ok=True)
    (f / "returns.html").write_text(
        html_page(
            "Возврат",
            shop_header() + "<main><p>Возврат товара в течение 14 дней через форму на сайте.</p></main>",
        ),
        encoding="utf-8",
    )
    write_pdf(
        f / "offer.pdf",
        [
            "Публичная оферта магазина «Северный Дом»",
            "Товары обмену и возврату не подлежат.",
            "Возврат не осуществляется.",
        ],
    )
    dump_case(
        f,
        dict(
            id="shop_02_contradicted",
            profile_id="ecommerce",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="severny-dom.example", plan_closed=True, pages_fetched=2, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="returns.html", url="https://severny-dom.example/returns", format="HTML"),
                dict(file="offer.pdf", url="https://severny-dom.example/offer.pdf", format="PDF"),
            ],
            expected=dict(SHOP_RETURN_POLICY="contradicted"),
        ),
    )

    f = FIX / "shop_03_insufficient"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page(
            "Заголовки",
            shop_header()
            + "<main><h2>Условия доставки</h2><h2>Стоимость доставки</h2><h2>Порядок возврата</h2>"
            + "<p>Раздел заполняется.</p></main>",
        ),
        encoding="utf-8",
    )
    dump_case(
        f,
        dict(
            id="shop_03_insufficient",
            profile_id="ecommerce",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="severny-dom.example", plan_closed=True, pages_fetched=1, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[dict(file="index.html", url="https://severny-dom.example/", format="HTML")],
            expected=dict(SHOP_DELIVERY_COST="insufficient", SHOP_RETURN_POLICY="insufficient"),
        ),
    )

    f = FIX / "shop_04_compatible_zones"
    f.mkdir(parents=True, exist_ok=True)
    (f / "delivery.html").write_text(
        html_page(
            "Зоны",
            shop_header()
            + "<main><p>Срок доставки 4 дня курьером.</p>"
            + "<p>Доставка по Москве 300 ₽.</p>"
            + "<p>Доставка по России 700 ₽.</p>"
            + "<p>Возврат в течение 7 дней, заявление на email.</p></main>",
        ),
        encoding="utf-8",
    )
    dump_case(
        f,
        dict(
            id="shop_04_compatible_zones",
            profile_id="ecommerce",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="severny-dom.example", plan_closed=True, pages_fetched=1, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[dict(file="delivery.html", url="https://severny-dom.example/delivery", format="HTML")],
            expected=dict(SHOP_DELIVERY_COST="confirmed"),
        ),
    )

    f = FIX / "shop_05_not_applicable"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page(
            "Цифра",
            shop_header()
            + "<main><p>В этом магазине продаются исключительно цифровые лицензии.</p>"
            + "<p>Только цифровые невозвратные лицензии без физической доставки.</p></main>",
        ),
        encoding="utf-8",
    )
    dump_case(
        f,
        dict(
            id="shop_05_not_applicable",
            profile_id="ecommerce",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="severny-dom.example", plan_closed=True, pages_fetched=1, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[dict(file="index.html", url="https://severny-dom.example/", format="HTML")],
            expected=dict(SHOP_DELIVERY_TERMS="not_applicable", SHOP_RETURN_POLICY="not_applicable"),
        ),
    )

    f = FIX / "shop_06_incomplete_scan"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page("Скан оферты", shop_header() + "<main><p>Условия возврата приведены в PDF-оферте.</p></main>"),
        encoding="utf-8",
    )
    write_scan_pdf(f / "offer-scan.pdf")
    dump_case(
        f,
        dict(
            id="shop_06_incomplete_scan",
            profile_id="ecommerce",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="severny-dom.example", plan_closed=True, pages_fetched=2, pages_failed=0, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="index.html", url="https://severny-dom.example/", format="HTML"),
                dict(file="offer-scan.pdf", url="https://severny-dom.example/offer-scan.pdf", format="PDF"),
            ],
            expected=dict(SHOP_RETURN_POLICY="incomplete_coverage"),
        ),
    )

    f = FIX / "shop_07_technical_error"
    f.mkdir(parents=True, exist_ok=True)
    (f / "index.html").write_text(
        html_page("Битый прайс", shop_header() + "<main><p>Тарифы доставки вынесены в таблицу.</p></main>"),
        encoding="utf-8",
    )
    (f / "broken.xlsx").write_bytes(b"PK\x03\x04not-a-valid-xlsx")
    dump_case(
        f,
        dict(
            id="shop_07_technical_error",
            profile_id="ecommerce",
            profile_version="1.0.0",
            crawl_meta=dict(target_domain="severny-dom.example", plan_closed=True, pages_fetched=2, pages_failed=1, pages_skipped_robots=0, limits_hit=[]),
            documents=[
                dict(file="index.html", url="https://severny-dom.example/", format="HTML"),
                dict(file="broken.xlsx", url="https://severny-dom.example/delivery.xlsx", format="XLSX"),
            ],
            expected=dict(COMMON_ORG_CONTACTS="confirmed"),
        ),
    )


if __name__ == "__main__":
    build()
    print("fixtures written to", FIX)
