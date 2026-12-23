# -*- coding: utf-8 -*-
"""
webpilot_core/extract.py - Data extraction from HTML with CSS selectors, shared by both engines.

The browser engine extracts from the rendered page (``page.content()``) with these same functions, so a routine gives
the same rows whether it runs on the HTTP engine or on the browser.
"""
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from webpilot_core.errors import PilotError, selector_not_found

MAX_ROWS = 5000
MAX_VALUE_CHARS = 4000
URL_ATTRIBUTES = ("href", "src", "action", "data-src", "poster")
_SPACES = re.compile(r"\s+")


def parse(html: str) -> BeautifulSoup:
    """Parse a page with ``lxml`` (fast C parser, shipped as a wheel). Call it off the event loop for big pages."""
    return BeautifulSoup(html or "", "lxml")


def text_of(el: Tag) -> str:
    """Visible text of an element, with spaces collapsed."""
    return _SPACES.sub(" ", el.get_text(" ", strip=True)).strip()[:MAX_VALUE_CHARS]


def select(soup: BeautifulSoup, selector: str) -> List[Tag]:
    """All matches of a CSS selector; an invalid selector is a structured error."""
    try:
        return list(soup.select(selector, limit=MAX_ROWS))
    except Exception:  # noqa: BLE001 - soupsieve raises several types for bad selectors
        raise PilotError("INVALID_SELECTOR", f"O seletor '{selector[:120]}' não é um seletor CSS válido.",
                         "A extração usa seletores CSS.",
                         "Use um seletor CSS (ex.: div.produto, #preco); Inspecionar sugere os seletores.") from None


def attribute_of(el: Tag, attribute: str, base_url: str) -> Optional[str]:
    """Attribute value; addresses (href, src...) come back absolute."""
    value = el.get(attribute)
    if isinstance(value, list):
        value = " ".join(value)
    if value is None:
        return None
    value = str(value).strip()[:MAX_VALUE_CHARS]
    if attribute.lower() in URL_ATTRIBUTES and base_url.startswith("http"):
        return urljoin(base_url, value)
    return value


def extract_text(soup: BeautifulSoup, selector: str, multiple: bool) -> Any:
    """Text of the first match, or of every match when ``multiple``."""
    found = select(soup, selector)
    if not found:
        raise selector_not_found(selector)
    return [text_of(el) for el in found] if multiple else text_of(found[0])


def extract_attribute(soup: BeautifulSoup, selector: str, attribute: str, multiple: bool, base_url: str) -> Any:
    """Attribute of the first match, or of every match when ``multiple``."""
    found = select(soup, selector)
    if not found:
        raise selector_not_found(selector)
    values = [attribute_of(el, attribute, base_url) for el in found]
    if multiple:
        return [v for v in values if v is not None]
    if values[0] is None:
        raise PilotError("ATTRIBUTE_NOT_FOUND", f"O elemento '{selector[:120]}' não tem o atributo '{attribute}'.",
                         "O elemento existe, mas sem esse atributo.",
                         "Confira o nome do atributo com Inspecionar (ex.: href em links, src em imagens).")
    return values[0]


def _header_keys(cells: List[str]) -> List[str]:
    keys, seen = [], {}
    for i, cell in enumerate(cells, start=1):
        key = cell or f"coluna_{i}"
        seen[key] = seen.get(key, 0) + 1
        keys.append(key if seen[key] == 1 else f"{key}_{seen[key]}")
    return keys


def extract_table(soup: BeautifulSoup, selector: str) -> List[Dict[str, Optional[str]]]:
    """A ``<table>`` as rows keyed by the header text (``coluna_N`` when there is no header)."""
    found = select(soup, selector or "table")
    if not found:
        raise selector_not_found(selector or "table")
    table = found[0] if found[0].name == "table" else (found[0].find("table") or found[0])
    rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
    if not rows:
        return []
    header_row = next((tr for tr in rows if tr.find("th") and not tr.find("td")), None)
    body = [tr for tr in rows if tr is not header_row and tr.find("td")]
    width = max((len(tr.find_all(["td", "th"])) for tr in body), default=0)
    head_cells = [text_of(c) for c in header_row.find_all(["th", "td"])] if header_row else []
    keys = _header_keys(head_cells + [""] * max(0, width - len(head_cells)))
    out: List[Dict[str, Optional[str]]] = []
    for tr in body[:MAX_ROWS]:
        cells = [text_of(c) for c in tr.find_all(["td", "th"])]
        out.append({key: (cells[i] if i < len(cells) else None) for i, key in enumerate(keys)})
    return out


def extract_list(soup: BeautifulSoup, selector: str, fields: List[Tuple[str, str, str]],
                 base_url: str) -> List[Dict[str, Optional[str]]]:
    """
    One row per element matching ``selector``; each field reads text or an attribute inside it.

    @pattern Specification
    @governedBy docs/overview.md
    @preExecution ``fields`` already parsed by ``actions.parse_field``.
    @postExecution Rows (possibly empty: a search without results is not an error); missing fields are ``None``.
    """
    rows: List[Dict[str, Optional[str]]] = []
    for block in select(soup, selector):
        row: Dict[str, Optional[str]] = {}
        for name, sub, attribute in fields:
            target: Optional[Tag] = block
            if sub:
                try:
                    target = block.select_one(sub)
                except Exception:  # noqa: BLE001 - checked by the validator; keep the row
                    target = None
            if target is None:
                row[name] = None
            elif attribute:
                row[name] = attribute_of(target, attribute, base_url)
            else:
                row[name] = text_of(target)
        rows.append(row)
    return rows


_HIDDEN_PARENTS = frozenset({"script", "style", "noscript", "template", "head", "title"})


def page_text(soup: BeautifulSoup) -> str:
    """Visible text of the whole page, without scripts and styles; the cached soup is not changed."""
    parts = [str(s) for s in soup.find_all(string=True)
             if s.parent is not None and s.parent.name not in _HIDDEN_PARENTS and type(s).__name__ == "NavigableString"]
    return _SPACES.sub(" ", " ".join(parts)).strip()


def contains(haystack: str, needle: str) -> bool:
    """Case- and space-insensitive containment."""
    norm = lambda s: _SPACES.sub(" ", (s or "").casefold()).strip()  # noqa: E731
    return norm(needle) in norm(haystack)
