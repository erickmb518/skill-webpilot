# -*- coding: utf-8 -*-
"""tests/test_captcha.py - Captcha services (mocked network), the solve_captcha step and its validation."""
import asyncio
import base64
import json
from types import SimpleNamespace
from typing import Any, Dict, List

import httpx
import pytest

from webpilot_core import captcha
from webpilot_core.errors import PilotError
from webpilot_core.validation import validate_routine

from tests.fakes import FakeRun, ScriptedBrowser

ENV = ("CAPTCHA_SERVICE", "CAPTCHA_WEBHOOK_URL", "CAPTCHA_WEBHOOK_TOKEN", "TWOCAPTCHA_KEY", "ANTICAPTCHA_KEY",
       "DBC_USERNAME", "DBC_PASSWORD")
PNG = b"\x89PNG imagem"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch) -> None:
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


async def no_wait(_s: float) -> None:
    return None


def test_service_choice_is_explicit_and_never_falls_back(monkeypatch) -> None:
    with pytest.raises(PilotError) as none:
        captcha.resolve_service("padrao")
    assert none.value.code == "CAPTCHA_NOT_CONFIGURED" and "ia" in none.value.fix
    assert captcha.resolve_service("ia") == "ia"
    monkeypatch.setenv("TWOCAPTCHA_KEY", "k")
    monkeypatch.setenv("CAPTCHA_WEBHOOK_URL", "https://wf.exemplo.com/webhook/resolver-captcha")
    assert captcha.resolve_service("padrao") == "webhook"
    monkeypatch.setenv("CAPTCHA_SERVICE", "2captcha")
    assert captcha.resolve_service("") == "2captcha"
    with pytest.raises(PilotError) as missing:
        captcha.resolve_service("deathbycaptcha")
    assert missing.value.code == "CAPTCHA_NOT_CONFIGURED"
    with pytest.raises(PilotError) as unknown:
        captcha.resolve_service("outro")
    assert unknown.value.code == "CAPTCHA_SERVICE_UNKNOWN"


def test_company_webhook_contract(monkeypatch) -> None:
    monkeypatch.setenv("CAPTCHA_WEBHOOK_URL", "https://wf.exemplo.com/webhook/resolver-captcha")
    monkeypatch.setenv("CAPTCHA_WEBHOOK_TOKEN", "tok")
    seen: Dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(auth=request.headers.get("authorization"), body=json.loads(request.content))
        return httpx.Response(200, json={"texto": " DZ NL 5R "})

    out = asyncio.run(captcha.solve(PNG, "webhook", transport=httpx.MockTransport(handler)))
    assert out == {"text": "DZNL5R", "service": "webhook"} and seen["auth"] == "Bearer tok"
    assert base64.b64decode(seen["body"]["imagem_base64"]) == PNG
    bad = httpx.MockTransport(lambda _r: httpx.Response(200, json={"status": "erro"}))
    with pytest.raises(PilotError) as failed:
        asyncio.run(captcha.solve(PNG, "webhook", transport=bad))
    assert failed.value.code == "CAPTCHA_FAILED" and "tok" not in failed.value.why


@pytest.mark.parametrize("service,env,host", [("2captcha", "TWOCAPTCHA_KEY", "api.2captcha.com"),
                                              ("anticaptcha", "ANTICAPTCHA_KEY", "api.anti-captcha.com")])
def test_task_services_poll_until_ready(monkeypatch, service: str, env: str, host: str) -> None:
    monkeypatch.setenv(env, "chave")
    calls: List[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == host
        body = json.loads(request.content)
        calls.append(request.url.path)
        if request.url.path == "/createTask":
            assert body["task"]["type"] == "ImageToTextTask" and body["clientKey"] == "chave"
            return httpx.Response(200, json={"errorId": 0, "taskId": 7})
        ready = calls.count("/getTaskResult") >= 2
        return httpx.Response(200, json={"errorId": 0, "status": "ready" if ready else "processing",
                                         "solution": {"text": "ab12"}})

    out = asyncio.run(captcha.solve(PNG, service, transport=httpx.MockTransport(handler), sleep=no_wait))
    assert out["text"] == "ab12" and calls == ["/createTask", "/getTaskResult", "/getTaskResult"]


def test_deathbycaptcha_polls_the_upload(monkeypatch) -> None:
    monkeypatch.setenv("DBC_USERNAME", "ana")
    monkeypatch.setenv("DBC_PASSWORD", "segredo")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert b"captchafile=base64" in request.content
            return httpx.Response(200, json={"captcha": 9, "text": ""})
        return httpx.Response(200, json={"captcha": 9, "text": "xyz9"})

    out = asyncio.run(captcha.solve(PNG, "deathbycaptcha", transport=httpx.MockTransport(handler), sleep=no_wait))
    assert out == {"text": "xyz9", "service": "deathbycaptcha"}


def test_ia_reads_the_image_with_nexstudios_ai() -> None:
    sent: List[Dict[str, Any]] = []

    def platform(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"model": "m", "parts": [{"text": "k7Pq"}]})

    model = SimpleNamespace(model_url="http://nexstudio.test/model/generate", model_token="tok")
    out = asyncio.run(captcha.solve(PNG, "ia", transport=httpx.MockTransport(platform), model=model))
    assert out == {"text": "k7Pq", "service": "ia"}
    assert sent[0]["contents"][0]["parts"][0]["inlineData"]["mimeType"] == "image/png"
    with pytest.raises(PilotError) as missing:  # executions and the Studio panel get no model token
        asyncio.run(captcha.solve(PNG, "ia", transport=httpx.MockTransport(platform), model=None))
    assert missing.value.code == "CAPTCHA_IA_NOT_AVAILABLE"


def test_step_is_validated_and_runs_in_the_routine(monkeypatch) -> None:
    from tests.test_runner import run

    step = {"action": "solve_captcha", "selector": "#cipCaptchaImg", "save_as": "captcha", "service": "outro"}
    bad = {"name": "P", "engine": "browser", "start_url": "https://portal.exemplo.com", "steps": [step]}
    assert "INVALID_FIELD" in [i.code for i in validate_routine(bad)]
    assert "STEP_NEEDS_BROWSER" in [i.code for i in validate_routine({**bad, "engine": "http"})]

    async def fake_solve(image: bytes, service: str, secret: Any = None, **_kw: Any) -> Dict[str, str]:
        assert image == b"\x89PNG captcha" and service == "webhook"
        return {"text": "DZNL5R", "service": service}

    monkeypatch.setattr(captcha, "solve", fake_solve)
    art = {"name": "P", "engine": "browser", "start_url": "https://portal.exemplo.com", "steps": [
        {**step, "service": "webhook"},
        {"action": "fill", "selector": "#captcha", "value": "{{vars.captcha}}"}]}
    browser = ScriptedBrowser({"https://portal.exemplo.com": "<img id='cipCaptchaImg'><input id='captcha'>"})
    run(FakeRun(art), browser)
    assert ("element_image", "#cipCaptchaImg") in browser.actions and ("fill", "#captcha", "DZNL5R") in browser.actions


def test_persons_key_comes_first_and_is_parsed(monkeypatch) -> None:
    monkeypatch.setenv("CAPTCHA_WEBHOOK_URL", "http://n8n.interno:5678/webhook/resolver-captcha")
    own = {"CAPTCHA": "deathbycaptcha:ana:se:nha"}.get
    assert captcha.resolve("padrao", lambda n: own(n, "")) == (
        "deathbycaptcha", {"username": "ana", "password": "se:nha"}, True)
    name, creds, mine = captcha.resolve("webhook", lambda n: own(n, ""))
    assert (name, mine) == ("webhook", False) and creds["url"].startswith("http://n8n.interno")
    assert captcha.person_key("Empresa:https://wf.exemplo.com/w|tok") == (
        "webhook", {"url": "https://wf.exemplo.com/w", "token": "tok"})
    assert captcha.person_key("ia") == ("ia", {})
    for bad, code in (("2captcha:", "CAPTCHA_NOT_CONFIGURED"), ("capmonster:x", "CAPTCHA_SERVICE_UNKNOWN")):
        with pytest.raises(PilotError) as err:
            captcha.person_key(bad)
        assert err.value.code == code


def test_persons_webhook_never_reaches_internal_addresses() -> None:
    hit: List[str] = []
    transport = httpx.MockTransport(lambda r: hit.append(str(r.url)) or httpx.Response(200, json={"texto": "x"}))
    with pytest.raises(PilotError) as err:
        asyncio.run(captcha.solve(PNG, "padrao", {"CAPTCHA": "webhook:http://127.0.0.1:5678/w"}.get,
                                  transport=transport))
    assert err.value.code != "CAPTCHA_FAILED" and hit == []


def test_persons_2captcha_key_is_used(monkeypatch) -> None:
    monkeypatch.setenv("TWOCAPTCHA_KEY", "da-habilidade")
    keys: List[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        keys.append(body["clientKey"])
        if request.url.path == "/createTask":
            return httpx.Response(200, json={"errorId": 0, "taskId": 1})
        return httpx.Response(200, json={"errorId": 0, "status": "ready", "solution": {"text": "q1"}})

    out = asyncio.run(captcha.solve(PNG, "2captcha", {"CAPTCHA": "2captcha:minha"}.get,
                                    transport=httpx.MockTransport(handler), sleep=no_wait))
    assert out["text"] == "q1" and set(keys) == {"minha"}


def test_ia_in_an_execution_uses_the_model_of_the_run(monkeypatch) -> None:
    from tests.test_runner import run

    seen: Dict[str, Any] = {}

    async def fake_solve(image: bytes, service: str, secret: Any = None, **kw: Any) -> Dict[str, str]:
        seen["model"] = kw.get("model")
        return {"text": "K7PQ", "service": service}

    monkeypatch.setattr(captcha, "solve", fake_solve)
    art = {"name": "P", "engine": "browser", "start_url": "https://portal.exemplo.com", "steps": [
        {"action": "solve_captcha", "selector": "#img", "save_as": "captcha", "service": "ia"}]}
    fake = FakeRun(art)
    fake.call.model_url, fake.call.model_token = "http://nexstudio.test/model/generate", "tok-exec"
    run(fake, ScriptedBrowser({"https://portal.exemplo.com": "<img id='img'>"}))
    assert seen["model"].model_token == "tok-exec"  # the execution's own token (nexStudio sends it for the whole run)


def test_studio_prefers_the_coach_call_and_falls_back_to_the_panel_request() -> None:
    from webpilot_core.studio.session import StudioSession, model_of

    session = StudioSession(key=("cbr", "ana"), engine=None)  # type: ignore[arg-type]
    assert model_of(session).model_token == ""  # neither a tool call nor a panel request brought the AI
    session.model = SimpleNamespace(model_url="http://h/m", model_token="tok-painel")
    session.ai_model = "gemini-3.5-flash"
    assert model_of(session).model_token == "tok-painel" and model_of(session).ai_model == "gemini-3.5-flash"
