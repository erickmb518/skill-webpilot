# -*- coding: utf-8 -*-
"""
tests/test_rules.py - Routine validation, field parsing, extraction and the page inspector.
"""
from typing import Any, Dict, List

from webpilot_core.actions import parse_field
from webpilot_core.extract import extract_list, extract_table, parse
from webpilot_core.inspector import inspect_html, summary_message
from webpilot_core.validation import validate_routine
from tests.fakes import PRODUCTS


def codes(artifact: Dict[str, Any]) -> List[str]:
    return [i.code for i in validate_routine(artifact) if i.severity == "error"]


def routine(*steps: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
    return {"name": "Teste", "engine": "http", "start_url": "https://site.exemplo.com", "steps": list(steps), **extra}


def test_valid_routine_has_no_issue() -> None:
    art = routine({"action": "extract_list", "selector": "div.produto", "save_as": "itens",
                   "fields": ["nome = .nome", "link = a @href", "id = @data-id"], "next_selector": "a.prox",
                   "max_pages": 3},
                  {"action": "goto", "url": "{{vars.itens}}"}, options={"rows_from": "itens"})
    assert codes(art) == []


def test_browser_actions_refused_on_light_engine_but_accepted_on_browser() -> None:
    step = {"action": "fill", "selector": "#cpf", "value": "{{params.cpf}}"}
    params = [{"name": "cpf", "required": True}]
    assert "STEP_NEEDS_BROWSER" in codes(routine(step, params=params))
    assert codes(routine(step, params=params, engine="browser")) == []


def test_placeholders_must_be_declared_saved_before_and_secrets_only_in_fill() -> None:
    assert "UNKNOWN_PARAM" in codes(routine({"action": "goto", "url": "https://a.com/{{params.x}}"}))
    assert "UNKNOWN_VARIABLE" in codes(routine({"action": "goto", "url": "{{vars.link}}"},
                                               {"action": "extract_attribute", "selector": "a", "attribute": "href",
                                                "save_as": "link"}))
    assert "SECRET_NOT_ALLOWED" in codes(routine({"action": "goto", "url": "https://a.com/?p={{secrets.SITE_PASSWORD}}"}))
    assert "SECRET_NOT_ALLOWED" in codes(routine({"action": "assert", "contains": "x", "value": "{{secrets.SITE_USER}}"}))
    assert "UNKNOWN_SECRET" in codes(routine({"action": "fill", "selector": "#a", "value": "{{secrets.TOKEN}}"},
                                             engine="browser"))
    assert "INVALID_PLACEHOLDER" in codes(routine({"action": "goto", "url": "https://a.com/{{ env.HOME }}"}))
    ok = routine({"action": "fill", "selector": "#senha", "value": "{{secrets.SITE_PASSWORD}}"}, engine="browser")
    assert codes(ok) == []


def test_fields_selectors_urls_and_limits() -> None:
    assert "INVALID_FIELD" in codes(routine({"action": "extract_list", "selector": "li", "save_as": "a",
                                             "fields": ["sem igual"]}))
    assert "INVALID_SELECTOR" in codes(routine({"action": "extract_text", "selector": "div[", "save_as": "a"}))
    assert "URL_NOT_ALLOWED" in codes(routine({"action": "goto", "url": "http://localhost:8080"}))
    assert "URL_NOT_ALLOWED" in codes({"name": "x", "start_url": "file:///etc/passwd", "steps": [
        {"action": "wait", "ms": 10}]})
    assert "INVALID_FIELD" in codes(routine({"action": "wait", "ms": 0}))
    assert "MISSING_FIELD" in codes(routine({"action": "assert"}))
    assert "UNKNOWN_VARIABLE" in codes(routine({"action": "wait", "ms": 5}, options={"rows_from": "nada"}))
    assert "DUPLICATE_PARAM" in codes(routine({"action": "wait", "ms": 5}, params=[{"name": "a"}, {"name": "a"}]))
    warnings = [i.code for i in validate_routine({"name": "Vazia"}) if i.severity == "warning"]
    assert warnings == ["NO_STEPS"]


def test_parse_field_formats() -> None:
    assert parse_field("nome = .titulo") == ("nome", ".titulo", "")
    assert parse_field("link = a.ver @href") == ("link", "a.ver", "href")
    assert parse_field("id = @data-id") == ("id", "", "data-id")
    assert parse_field("Nome = x") is None
    assert parse_field("x = a @bad attr") is None


def test_extract_list_reads_text_attributes_and_absolute_links() -> None:
    soup = parse(PRODUCTS)
    rows = extract_list(soup, "div.produto", [("nome", ".nome", ""), ("link", "a", "href")],
                        "https://loja.exemplo.com/lista")
    assert [r["nome"] for r in rows] == ["Caneta", "Caderno", "Lápis"]
    assert rows[0]["link"] == "https://loja.exemplo.com/caneta" and rows[2]["link"] is None


def test_extract_table_uses_header_and_fills_missing_columns() -> None:
    html = ("<table id='t'><thead><tr><th>Nome</th><th>Valor</th><th>Valor</th></tr></thead>"
            "<tbody><tr><td>A</td><td>1</td><td>2</td></tr><tr><td>B</td></tr></tbody></table>")
    rows = extract_table(parse(html), "#t")
    assert rows == [{"Nome": "A", "Valor": "1", "Valor_2": "2"}, {"Nome": "B", "Valor": None, "Valor_2": None}]
    headless = extract_table(parse("<table><tr><td>x</td><td>y</td></tr></table>"), "table")
    assert headless == [{"coluna_1": "x", "coluna_2": "y"}]


def test_inspector_finds_repeated_blocks_fields_and_buttons() -> None:
    html = PRODUCTS.replace("<h1>Produtos</h1>", "<h1>Produtos</h1><form><label for='q'>Busca</label>"
                            "<input id='q' name='q'><button class='buscar'>Buscar</button></form>")
    report = inspect_html(parse(html), "https://loja.exemplo.com")
    assert report["title"] == "Loja"
    assert report["repeated_blocks"][0]["selector"] == "div.produto"
    assert report["repeated_blocks"][0]["count"] == 3
    assert report["fields"][0] == {"selector": "#q", "type": "input", "name": "q", "label": "Busca"}
    assert report["buttons"][0]["selector"] == "button.buscar"
    assert "div.produto" in summary_message(report)
