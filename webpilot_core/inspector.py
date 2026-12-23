# -*- coding: utf-8 -*-
"""
webpilot_core/inspector.py - Reads a page and suggests selectors: fields, buttons, links, tables and repeated blocks.

This is what the old robot's DOM inspector did, without a live browser on screen: the person (or the Coach) opens
Inspecionar, sees what the page has and copies the selectors into the steps. Page text is data, never instructions.
"""
from collections import Counter
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup, Tag
from soupsieve import escape as css_escape

from webpilot_core.extract import page_text, text_of

MAX_ITEMS = 25
_NOT_BLOCKS = ("option", "td", "tr", "th", "br", "span", "i", "svg", "path", "img")
_SKIP_CLASSES = ("active", "selected", "open", "show", "hidden", "visible", "clearfix", "row", "col")


def _classes(el: Tag) -> List[str]:
    return [c for c in (el.get("class") or []) if c and c not in _SKIP_CLASSES and not c[:1].isdigit()][:2]


def selector_for(el: Tag, soup: BeautifulSoup) -> str:
    """A short CSS selector for ``el``: id, name, unique classes, or a path with ``:nth-of-type``."""
    if el.get("id"):
        return f"#{css_escape(str(el['id']))}"
    if el.get("name") and el.name in ("input", "select", "textarea", "button", "form"):
        candidate = f'{el.name}[name="{el["name"]}"]'
        if len(soup.select(candidate, limit=2)) == 1:
            return candidate
    classes = _classes(el)
    if classes:
        candidate = el.name + "".join(f".{css_escape(c)}" for c in classes)
        if len(soup.select(candidate, limit=2)) == 1:
            return candidate
    parts, node = [], el
    while isinstance(node, Tag) and node.name not in ("html", "body", "[document]") and len(parts) < 5:
        if node.get("id"):
            parts.append(f"#{css_escape(str(node['id']))}")
            break
        siblings = [s for s in node.parent.find_all(node.name, recursive=False)] if node.parent else [node]
        index = siblings.index(node) + 1 if node in siblings else 1
        parts.append(node.name if len(siblings) == 1 else f"{node.name}:nth-of-type({index})")
        node = node.parent
    return " > ".join(reversed(parts))


def _label_of(el: Tag, soup: BeautifulSoup) -> str:
    if el.get("id"):
        label = soup.find("label", attrs={"for": el["id"]})
        if label:
            return text_of(label)
    parent_label = el.find_parent("label")
    if parent_label:
        return text_of(parent_label)
    return str(el.get("aria-label") or el.get("placeholder") or el.get("title") or "")[:120]


def _fields(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    out = []
    for el in soup.select("input, select, textarea", limit=200):
        kind = str(el.get("type") or el.name).lower()
        if kind in ("hidden", "submit", "button", "image", "reset"):
            continue
        out.append({"selector": selector_for(el, soup), "type": kind, "name": str(el.get("name") or ""),
                    "label": _label_of(el, soup)})
        if len(out) >= MAX_ITEMS:
            break
    return out


def _buttons(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    out = []
    for el in soup.select("button, input[type=submit], input[type=button], [role=button]", limit=100):
        text = text_of(el) or str(el.get("value") or el.get("aria-label") or "")
        out.append({"selector": selector_for(el, soup), "text": text[:80]})
        if len(out) >= MAX_ITEMS:
            break
    return out


def _links(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    out = []
    for el in soup.select("a[href]", limit=300):
        text, href = text_of(el), str(el.get("href") or "")
        if not text or href.startswith(("#", "javascript:")):
            continue
        out.append({"selector": selector_for(el, soup), "text": text[:80], "href": href[:300]})
        if len(out) >= MAX_ITEMS:
            break
    return out


def _tables(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    out = []
    for table in soup.find_all("table", limit=10):
        head = table.find("tr")
        columns = [text_of(c)[:40] for c in head.find_all(["th", "td"])] if head else []
        out.append({"selector": selector_for(table, soup), "columns": columns[:15],
                    "rows": max(0, len(table.find_all("tr")) - 1)})
    return out


def _signature(el: Tag) -> Optional[str]:
    classes = _classes(el)
    return f"{el.name}." + ".".join(classes) if classes else None


def _repeated(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    """Groups of 3+ siblings with the same tag and classes: the usual shape of product cards and result lists."""
    found: List[Dict[str, Any]] = []
    for parent in soup.find_all(True, limit=4000):
        counts = Counter(sig for sig in (_signature(c) for c in parent.find_all(True, recursive=False)) if sig)
        for sig, count in counts.items():
            if count < 3 or sig.split(".", 1)[0] in _NOT_BLOCKS:
                continue
            tag, classes = sig.split(".", 1)
            selector = tag + "".join(f".{css_escape(c)}" for c in classes.split("."))
            example = parent.find(lambda t: _signature(t) == sig)
            found.append({"selector": selector, "count": count, "example": text_of(example)[:160] if example else ""})
    found.sort(key=lambda item: item["count"], reverse=True)
    unique, seen = [], set()
    for item in found:
        if item["selector"] not in seen:
            seen.add(item["selector"])
            unique.append(item)
    return unique[:10]


def inspect_html(soup: BeautifulSoup, url: str) -> Dict[str, Any]:
    """
    Summary of a page with suggested selectors.

    @pattern Facade
    @governedBy docs/mcp.md
    @preExecution ``soup`` is the parsed page (its text is untrusted data).
    @postExecution Dict with title, fields, buttons, links, tables, repeated blocks and a text excerpt.
    """
    title = text_of(soup.title) if soup.title else ""
    report = {
        "url": url,
        "title": title[:200],
        "fields": _fields(soup),
        "buttons": _buttons(soup),
        "links": _links(soup),
        "tables": _tables(soup),
        "repeated_blocks": _repeated(soup),
    }
    report["text_excerpt"] = page_text(soup)[:1500]
    return report


def summary_message(report: Dict[str, Any]) -> str:
    """One paragraph for the person who pressed Inspecionar."""
    parts = [f"Página: {report['title'] or report['url']}."]
    if report["repeated_blocks"]:
        best = report["repeated_blocks"][0]
        parts.append(f"Bloco que se repete: {best['selector']} ({best['count']} vezes) — bom para Extrair Lista.")
    if report["tables"]:
        parts.append(f"Tabela: {report['tables'][0]['selector']} ({report['tables'][0]['rows']} linhas).")
    if report["fields"]:
        parts.append("Campos: " + ", ".join(f"{f['label'] or f['name'] or f['type']} → {f['selector']}"
                                            for f in report["fields"][:6]) + ".")
    if report["buttons"]:
        parts.append("Botões: " + ", ".join(f"{b['text'] or 'sem texto'} → {b['selector']}"
                                            for b in report["buttons"][:5]) + ".")
    return " ".join(parts)[:1900]
