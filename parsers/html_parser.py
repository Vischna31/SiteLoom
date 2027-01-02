"""Чтение HTML: блоки с XPath, таблицы, ссылки. Без медицинских фильтров."""

from __future__ import annotations

import hashlib
import re

from lxml import etree, html

from audit_core.contracts import Block, Link, Locator, ParsedDocument, Table
from audit_core.versions import PARSER_HTML_VERSION

BOUNDARIES = set(
    "p div header footer article section aside address li h1 h2 h3 h4 h5 h6 tr blockquote dt dd br main body".split()
)
SKIP = set("script style noscript template svg".split())
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _decode(data: bytes) -> str:
    for enc in ("utf-8", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def html_blocks(tree):
    path = tree.getroottree()
    parts = []
    node = tree
    walker = etree.iterwalk(tree, events=("start", "end"))
    for event, elem in walker:
        tag = elem.tag
        if event == "start" and (not isinstance(tag, str) or tag in SKIP or "hidden" in elem.attrib):
            walker.skip_subtree()
            continue
        if tag in BOUNDARIES:
            if parts:
                text = " ".join(" ".join(parts).split())
                if text:
                    yield text, path.getpath(node), getattr(node, "tag", "") in HEADINGS
                parts = []
            node = elem if event == "start" else elem.getparent()
        if event == "start":
            if elem.text:
                parts.append(elem.text)
        elif elem.tail:
            parts.append(elem.tail)
    if parts:
        text = " ".join(" ".join(parts).split())
        if text:
            yield text, path.getpath(node) if node is not None else "/html", False


def _tables(tree) -> list[Table]:
    tables = []
    root = tree.getroottree()
    for table in tree.xpath("//table"):
        rows_nodes = table.xpath("./tr|./tbody/tr|./thead/tr|./tfoot/tr")
        parsed_rows = []
        locators = []
        for tr in rows_nodes:
            cells = [" ".join(c.text_content().split()) for c in tr.xpath("./th|./td")]
            if not any(cells):
                continue
            parsed_rows.append(cells)
            locators.append(Locator(kind="html_xpath", xpath=root.getpath(tr)))
        if not parsed_rows:
            continue
        headers = parsed_rows[0]
        body = parsed_rows[1:] if len(parsed_rows) > 1 else []
        body_locs = locators[1:] if len(locators) > 1 else []
        tables.append(
            Table(
                headers=headers,
                rows=body,
                locator=Locator(kind="html_xpath", xpath=root.getpath(table)),
                row_locators=body_locs,
            )
        )
    return tables


def parse_html(data: bytes, *, snapshot_id: str, url: str, fetched_at: str, sha256: str | None = None, http_status: int = 200) -> ParsedDocument:
    digest = sha256 or hashlib.sha256(data).hexdigest()
    issues: list[str] = []
    try:
        text = _decode(data)
        parser = html.HTMLParser(encoding="utf-8", remove_comments=True, no_network=True)
        tree = html.fromstring(text, parser=parser)
    except Exception as exc:
        return ParsedDocument(
            snapshot_id=snapshot_id,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            format="HTML",
            http_status=http_status,
            parse_status="error",
            parser_version=PARSER_HTML_VERSION,
            issues=[f"html_parse: {exc}"],
        )
    for tag in tree.xpath("//script|//style|//noscript|//template"):
        tag.drop_tree()
    blocks = [
        Block(text=txt, locator=Locator(kind="html_xpath", xpath=xp), is_heading=bool(is_h))
        for txt, xp, is_h in html_blocks(tree)
    ]
    links = []
    for a in tree.xpath("//a[@href]"):
        href = a.get("href") or ""
        links.append(Link(href=href, text=" ".join(a.text_content().split())[:160]))
    visible = " ".join(b.text for b in blocks)
    parse_status = "ok"
    raw_lower = text[:4000].lower()
    if len(visible) < 120 and (
        'id="root"' in raw_lower or "id='root'" in raw_lower or "__next_data__" in raw_lower or 'id="app"' in raw_lower
    ):
        parse_status = "js_required_suspected"
        issues.append("мало текста при признаках SPA")
    return ParsedDocument(
        snapshot_id=snapshot_id,
        url=url,
        fetched_at=fetched_at,
        sha256=digest,
        format="HTML",
        http_status=http_status,
        parse_status=parse_status,
        parser_version=PARSER_HTML_VERSION,
        blocks=blocks,
        tables=_tables(tree),
        links=links,
        issues=issues,
    )
