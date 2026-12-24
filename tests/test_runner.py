# -*- coding: utf-8 -*-
"""
tests/test_runner.py - Whole runs: pagination on the light engine, browser steps, secrets, failures and files.
"""
import asyncio
from types import SimpleNamespace
import json

import httpx
import pytest
from nexstudio_skill import Cancelled, SkillFailure

from app import webpilot_check_url, webpilot_inspect_page
from webpilot_core.engines import BrowserEngine, HttpEngine
from webpilot_core.errors import PilotError
from webpilot_core.runner import execute_routine
from webpilot_core.safe_http import set_resolver
from webpilot_core.suggest import clean_steps, suggest_steps
from tests.fakes import PRODUCTS, FakeRun, ScriptedBrowser, data_url

PAGE_1 = ("<div class='item'><b>A</b></div><div class='item'><b>B</b></div>"
          "<a class='prox' href='/lista?p=2'>próxima</a>")
PAGE_2 = "<div class='item'><b>C</b></div>"


@pytest.fixture
def site():
    set_resolver(lambda host, port: ["93.184.216.34"])

    def handler(request: httpx.Request) -> httpx.Response:
        body = PAGE_2 if request.url.params.get("p") == "2" else PAGE_1
        return httpx.Response(200, html=body, headers={"content-type": "text/html; charset=utf-8"})

    yield httpx.MockTransport(handler)
    set_resolver(None)


def run(fake: FakeRun, engine=None):
    factory = (lambda kind, options: engine) if engine is not None else None
    return asyncio.run(execute_routine(fake, factory))


def test_light_engine_follows_pagination_and_writes_csv(site) -> None:
    art = {"name": "Lista", "engine": "http", "start_url": "https://loja.exemplo.com/lista", "steps": [
        {"action": "extract_list", "selector": "div.item", "fields": ["nome = b"], "save_as": "itens",
         "next_selector": "a.prox", "max_pages": 5}]}
    fake = FakeRun(art)
    result = run(fake, HttpEngine(transport=site))
    assert result["row_count"] == 3 and result["pages_visited"] == 2
    assert [r["nome"] for r in result["rows"]] == ["A", "B", "C"]
    assert result["final_url"] == "https://loja.exemplo.com/lista?p=2"
    csv_text = fake.files["itens.csv"].decode("utf-8")
    assert csv_text.startswith("﻿nome") and "C" in csv_text
    assert json.loads(fake.files["dados.json"])["itens"][2] == {"nome": "C"}
    started = [e[1] for e in fake.events if e[0] == "step_started"]
    assert started == ["abrir", "inicio", "passo-1", "arquivos"]


def test_browser_login_masks_secret_and_saves_files() -> None:
    browser = ScriptedBrowser({"https://portal.exemplo.com": "<h1>Bem-vindo, Ana</h1><p id='saldo'>R$ 10</p>"})
    art = {"name": "Portal", "engine": "browser", "start_url": "https://portal.exemplo.com",
           "params": [{"name": "conta", "required": True}, {"name": "usuario", "required": True},
                      {"name": "senha", "required": True}], "steps": [
               {"action": "fill", "selector": "#usuario", "value": "{{params.usuario}}"},
               {"action": "fill", "selector": "#senha", "value": "{{params.senha}}"},
               {"action": "select", "selector": "#conta", "value": "{{params.conta}}"},
               {"action": "press", "key": "Enter"},
               {"action": "wait_for", "selector": "#saldo"},
               {"action": "assert", "contains": "Bem-vindo"},
               {"action": "extract_text", "selector": "#saldo", "save_as": "saldo"},
               {"action": "scroll", "amount": 500},
               {"action": "screenshot", "filename": "painel"},
               {"action": "download", "selector": "a.extrato", "save_as": "arquivo"}]}
    fake = FakeRun(art, {"params": [{"name": "conta", "value": "123"}, {"name": "usuario", "value": "ana"},
                                    {"name": "senha", "value": "s3gr3d0"}]})
    result = run(fake, browser)
    assert ("fill", "#senha", "s3gr3d0") in browser.actions and ("select", "#conta", "123") in browser.actions
    assert "s3gr3d0" not in json.dumps(fake.events, default=str)  # a password-like parameter is hidden in the timeline
    assert result["data"] == {"saldo": "R$ 10", "arquivo": "extrato.pdf"}
    assert {"painel.png", "extrato.pdf", "dados.json"} <= set(fake.files)
    assert browser.closed


def test_failure_names_the_step_saves_error_screenshot_and_closes() -> None:
    browser = ScriptedBrowser({"https://portal.exemplo.com": "<p>x</p>"})
    art = {"name": "Portal", "engine": "browser", "start_url": "https://portal.exemplo.com", "steps": [
        {"action": "click", "selector": "#quebrado", "optional": True, "title": "Fechar aviso"},
        {"action": "click", "selector": "#ok"},
        {"action": "extract_text", "selector": "#falta", "save_as": "x", "title": "Ler total"}]}
    fake = FakeRun(art)
    with pytest.raises(SkillFailure) as exc:
        run(fake, browser)
    assert exc.value.error.code == "SELECTOR_NOT_FOUND"
    assert exc.value.error.what.startswith("Passo 3 (Ler total):")
    assert "erro.png" in fake.files and browser.closed
    assert any(e[0] == "message" and "Passo 1 (Fechar aviso) pulado" in e[2] for e in fake.events)


def test_missing_secret_param_and_cancel() -> None:
    art = {"name": "P", "engine": "browser", "start_url": "https://portal.exemplo.com", "steps": [
        {"action": "fill", "selector": "#senha", "value": "{{secrets.SITE_PASSWORD}}"}]}
    with pytest.raises(SkillFailure) as exc:
        run(FakeRun(art), ScriptedBrowser({}))
    error = exc.value.error  # checked before running: says how to move the login to parameters
    assert error.code == "INVALID_ROUTINE" and "secrets.SITE_PASSWORD" in error.what + error.why + error.fix
    art_param = {"name": "P", "start_url": data_url("<p>x</p>"), "params": [{"name": "cpf", "required": True}],
                 "steps": [{"action": "wait", "ms": 10}]}
    with pytest.raises(SkillFailure) as exc:
        run(FakeRun(art_param))
    assert exc.value.error.code == "PARAM_REQUIRED"
    cancelled = FakeRun({"name": "P", "start_url": data_url("<p>x</p>"), "steps": [{"action": "wait", "ms": 9000}]})
    cancelled.cancel = True
    with pytest.raises(Cancelled):
        run(cancelled)


def test_invalid_routine_is_refused_before_opening() -> None:
    browser = ScriptedBrowser({})
    with pytest.raises(SkillFailure) as exc:
        run(FakeRun({"name": "P", "engine": "http", "steps": [{"action": "click", "selector": "#a"}]}), browser)
    assert exc.value.error.code == "INVALID_ROUTINE" and browser.actions == []


def test_browser_engine_without_endpoint_says_how_to_fix(monkeypatch) -> None:
    monkeypatch.delenv("BROWSER_WS_ENDPOINT", raising=False)
    with pytest.raises(PilotError) as exc:
        asyncio.run(BrowserEngine().open())
    assert exc.value.code == "BROWSER_NOT_CONFIGURED"


def test_tools_inspect_data_page_and_refuse_params() -> None:
    answer = asyncio.run(webpilot_inspect_page(data_url(PRODUCTS), "http"))
    assert answer["ok"] and answer["repeated_blocks"][0]["selector"] == "div.produto"
    refused = asyncio.run(webpilot_check_url("https://site.com/{{params.cpf}}"))
    assert refused == {"ok": False, "code": "URL_HAS_PARAMS", "message": refused["message"]}
    blocked = asyncio.run(webpilot_check_url("http://127.0.0.1:8080"))
    assert blocked["code"] == "URL_NOT_ALLOWED"


def test_suggestion_keeps_only_catalog_steps_and_needs_key() -> None:
    raw = {"steps": [{"action": "extract_text", "selector": "h1", "save_as": "t", "evil": "x"},
                     {"action": "run_python", "code": "import os"}, {"action": "wait", "ms": "500"}]}
    assert clean_steps(raw) == [{"action": "extract_text", "selector": "h1", "save_as": "t"},
                                {"action": "wait", "ms": 500}]
    with pytest.raises(PilotError) as exc:
        asyncio.run(suggest_steps("coletar", "http", {}, None))
    assert exc.value.code == "AI_NOT_AVAILABLE"
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"model": "gemini-3.8-flash", "parts": [{"text": json.dumps(raw)}],
                                         "prompt_tokens": 10, "completion_tokens": 5})

    call = SimpleNamespace(model_url="http://nexstudio.test/api/skills/host/v1/model/generate", model_token="tok")
    answer = asyncio.run(suggest_steps("coletar", "http", {}, call, httpx.MockTransport(handler)))
    assert seen["auth"] == "Bearer tok" and len(answer["steps"]) == 2
    assert answer["usage"]["prompt_tokens"] == 10 and answer["usage"]["provider"] == "nexstudio"
