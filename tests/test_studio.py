# -*- coding: utf-8 -*-
"""
tests/test_studio.py - Live studio without a browser: session store, how values are recorded, extraction proposals,
step editing, the panel token gate and the console test chat (with a simulated AI).
"""
import asyncio
import json
from typing import Any, Dict, List

import httpx
import pytest

from webpilot_core.errors import PilotError
from webpilot_core.studio import session as session_mod
from webpilot_core.studio.actions import StudioAction, _field_name, _typed_value, proposal
from webpilot_core.studio.service import steps_op
from webpilot_core.studio.session import StudioSession, StudioStore


class FakeEngine:
    def __init__(self) -> None:
        self.closed = False
        self.blocked = 0
        self._page = None

    async def close(self) -> None:
        self.closed = True


def test_store_one_session_per_person_with_limit_and_expiry(monkeypatch) -> None:
    store = StudioStore()

    async def scenario() -> None:
        first = FakeEngine()
        await store.open(("cbr", "ana"), first)
        await store.open(("cbr", "ana"), FakeEngine())
        assert first.closed and len(store) == 1
        monkeypatch.setattr(session_mod, "MAX_SESSIONS", 2)
        await store.open(("cbr", "bia"), FakeEngine())
        extra = FakeEngine()
        with pytest.raises(PilotError) as busy:
            await store.open(("cbr", "caio"), extra)
        assert busy.value.code == "STUDIO_BUSY" and extra.closed
        store.peek(("cbr", "bia")).touched -= session_mod.IDLE_SECONDS + 1
        with pytest.raises(PilotError) as gone:
            await store.get(("cbr", "bia"))
        assert gone.value.code == "STUDIO_NOT_OPEN"
        with pytest.raises(PilotError):
            store.key("", "ana")

    asyncio.run(scenario())


def _with_examples(**examples: str) -> StudioSession:
    return StudioSession(key=("cbr", "ana"), engine=FakeEngine(), examples=dict(examples))


def test_login_is_recorded_only_as_a_parameter() -> None:
    session = _with_examples(usuario="ana", senha="s3nha")
    assert _typed_value(session, StudioAction(action="fill", value="s3nha"), password=True) == ("s3nha", "{{params.senha}}")
    assert _typed_value(session, StudioAction(action="fill", value_from="param", param="usuario"), password=False) == \
        ("ana", "{{params.usuario}}")
    assert _typed_value(session, StudioAction(action="fill", value="123", value_from="param", param="cpf"), False) == \
        ("123", "{{params.cpf}}")
    assert _typed_value(session, StudioAction(action="fill", value="oi"), False) == ("oi", "oi")
    with pytest.raises(PilotError) as password:
        _typed_value(session, StudioAction(action="fill", value="outra"), True)
    assert password.value.code == "PASSWORD_NEEDS_PARAM"
    with pytest.raises(PilotError) as empty:
        _typed_value(session, StudioAction(action="fill", value_from="param", param="cpf"), False)
    assert empty.value.code == "PARAM_WITHOUT_EXAMPLE"
    with pytest.raises(PilotError):
        _typed_value(session, StudioAction(action="fill", value="x", value_from="param", param="CPF!"), False)


def test_extraction_proposals() -> None:
    assert proposal({"kind": "table", "selector": "table.dados"})["action"] == "extract_table"
    listed = proposal({"kind": "list", "block": "ul > li.item", "field": "span.price-tag", "link": "a", "image": False})
    assert listed["fields"] == ["price_tag = span.price-tag", "link = a @href"] and listed["selector"] == "ul > li.item"
    own = proposal({"kind": "list", "block": "div.tags > a.tag", "field": "", "link": "", "image": False})
    assert own["fields"] == ["texto =", "link = @href"]
    assert proposal({"kind": "text", "selector": "h1"}) == {"action": "extract_text", "title": "Texto",
                                                            "selector": "h1", "save_as": "texto"}
    assert _field_name("div img") == "imagem"


def test_steps_editing_and_routine_draft() -> None:
    session = StudioSession(key=("cbr", "ana"), engine=FakeEngine(), start_url="https://site.com/")
    for n in range(3):
        session.add_step({"action": "click", "selector": f"#b{n}"})
    session.params.add("cpf")
    steps_op(session, "move", index=2, to=0)
    assert [s["selector"] for s in session.steps] == ["#b2", "#b0", "#b1"]
    steps_op(session, "remove", index=1)
    out = steps_op(session, "list")
    assert out["routine"]["engine"] == "browser" and out["routine"]["params"][0]["name"] == "cpf"
    assert len(out["routine"]["steps"]) == 2
    with pytest.raises(PilotError):
        steps_op(session, "remove", index=9)
    steps_op(session, "clear")
    assert session.steps == [] and session.version > 0


def test_panel_routes_need_a_panel_token() -> None:
    from app import skill
    from nexstudio_skill.auth import PURPOSE_PANEL
    from nexstudio_skill.testing import local_harness

    with local_harness(skill) as (client, _conformance, plugin_url):
        asyncio.run(client.fetch_manifest())
        state = f"{plugin_url}/panels/studio/state"
        assert httpx.get(state).status_code == 401
        call_token = client.token()
        assert httpx.get(state, headers={"Authorization": f"Bearer {call_token}"}).status_code == 401
        panel = client.token(purpose=PURPOSE_PANEL)
        answer = httpx.get(state, headers={"Authorization": f"Bearer {panel}"})
        assert answer.status_code == 200 and answer.json() == {"ok": True, "open": False}
        assert httpx.get(f"{plugin_url}/panels/studio.html").status_code == 200


def test_console_chat_runs_tools_and_drops_images() -> None:
    from dev.chat import chat_turn

    replies = [
        {"parts": [{"functionCall": {"name": "webpilot_studio_look", "args": {"include_image": True}},
                    "thoughtSignature": "c2ln"}]},
        {"parts": [{"functionCall": {"name": "webpilot_studio_act", "args": {"action": "click", "element": 2}}}]},
        {"parts": [{"text": "Pronto: cliquei em Entrar."}]},
    ]
    sent: List[Dict[str, Any]] = []

    def gemini(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=replies[len(sent) - 1])

    calls: List[str] = []

    async def call_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        calls.append(name)
        answer = {"ok": True, "message": f"{name} ok"}
        if name == "webpilot_studio_look":
            answer["image_jpeg_base64"] = "AAAA"
        return answer

    from webpilot_core.ai import AIConfig
    model = AIConfig("http://nexstudio.test/api/skills/host/v1/model/generate", "tok")
    out = asyncio.run(chat_turn([], "entre no site", model, call_tool, transport=httpx.MockTransport(gemini)))
    assert calls == ["webpilot_studio_look", "webpilot_studio_act"] and out["reply"] == "Pronto: cliquei em Entrar."
    assert any("inlineData" in p for p in sent[1]["contents"][-1]["parts"])
    assert sent[1]["contents"][1]["parts"][0]["thoughtSignature"] == "c2ln"  # the model's parts go back unchanged
    assert "AAAA" not in json.dumps(out["history"]) and len(out["trace"]) == 2
    assert asyncio.run(chat_turn([], "oi", None, call_tool))["reply"].startswith("A IA do nexStudio não está disponível")


def test_scrolling_in_a_row_is_one_step() -> None:
    session = StudioSession(key=("cbr", "ana"), engine=FakeEngine(), start_url="https://site.com/")
    for amount in (300, 200, -100):
        session.add_step({"action": "scroll", "title": "Rolar página", "amount": amount})
    session.add_step({"action": "click", "selector": "#b"})
    session.add_step({"action": "scroll", "amount": 50})
    assert [s.get("amount") for s in session.steps] == [400, None, 50]


def test_screen_sends_the_newest_frame_and_never_queues() -> None:
    from webpilot_core.studio.screencast import Screencast, next_frame

    async def scenario() -> None:
        cast = Screencast(context=None, page=None, width=10, height=10)
        cast._cdp = object()  # pretend the browser screencast is running
        for data in (b"one", b"two", b"three"):
            cast.publish(data)
        assert await next_frame(cast, -1, lambda: None) == (3, b"three")  # frames in between are skipped

        waiting = asyncio.create_task(next_frame(cast, 3, lambda: None))
        await asyncio.sleep(0.05)
        cast.publish(b"four")
        assert await asyncio.wait_for(waiting, 2) == (4, b"four")
        state = {"open": True}
        waiting = asyncio.create_task(next_frame(cast, 4, lambda: None, lambda: state["open"]))
        state["open"] = False  # studio closed or reopened: the request ends instead of waiting on the old page
        assert await asyncio.wait_for(waiting, 3) == (4, b"four")

    asyncio.run(scenario())


def test_typing_on_the_screen_records_parameters_and_never_a_password() -> None:
    from webpilot_core.studio.actions import _screen_value

    session = _with_examples(usuario="ana", senha="s3nha")
    assert _screen_value(session, "ana", False) == "{{params.usuario}}"
    assert _screen_value(session, "s3nha", True) == "{{params.senha}}"
    assert _screen_value(session, "outra", True) is None
    assert _screen_value(session, "livros", False) == "livros"