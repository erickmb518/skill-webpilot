# -*- coding: utf-8 -*-
"""
tests/test_studio_live.py - The studio against a real browser server (skipped without ``BROWSER_WS_ENDPOINT``).

    BROWSER_WS_ENDPOINT=ws://127.0.0.1:3999/ .venv/bin/python -m pytest -q tests/test_studio_live.py
"""
import asyncio
import os

import pytest

from webpilot_core.errors import PilotError

from tests.fakes import data_url

pytestmark = pytest.mark.skipif(not os.environ.get("BROWSER_WS_ENDPOINT"), reason="sem servidor de navegador")

LOGIN = """<html><body><form onsubmit="document.body.innerHTML='<ul class=lista><li class=item><b class=nome>A</b></li><li class=item><b class=nome>B</b></li><li class=item><b class=nome>C</b></li></ul>'; return false">
<input id="user" name="user"><input id="pass" type="password"><button id="go">Entrar</button></form></body></html>"""


def test_studio_records_login_and_extraction() -> None:
    from webpilot_core.studio import actions
    from webpilot_core.studio.actions import StudioAction
    from webpilot_core.studio.service import open_studio
    from webpilot_core.studio.session import store
    from webpilot_core.validation import validate_routine

    params = [{"name": "usuario", "example": "ana"}, {"name": "senha", "example": "s3nha"}]

    async def scenario() -> None:
        key = ("teste", "live")
        await open_studio(key, data_url(LOGIN), declared=params)
        session = await store.get(key)
        seen = await actions.look(session)
        assert any("#user" in line for line in seen["lines"])
        await actions.perform(session, StudioAction(action="fill", selector="#user", value_from="param", param="usuario"))
        with pytest.raises(PilotError) as refused:  # a password that is no parameter is never recorded
            await actions.perform(session, StudioAction(action="fill", selector="#pass", value="digitada"))
        assert refused.value.code == "PASSWORD_NEEDS_PARAM"
        await actions.perform(session, StudioAction(action="fill", selector="#pass", value="s3nha"))
        await session.page.focus("#pass")
        await actions.perform(session, StudioAction(action="type", text="x"))
        typed = await actions.perform(session, StudioAction(action="commit_typing"))
        assert typed["step"] is None and "s3nhax" not in str(session.steps)
        assert await session.page.input_value("#user") == "ana"
        await actions.perform(session, StudioAction(action="click", selector="#go"))
        box = await session.page.locator("b.nome").first.bounding_box()
        picked = await actions.pick(session, int(box["x"] + 2), int(box["y"] + 2))
        assert picked["count"] == 3 and picked["preview"][0] == {"nome": "A"}
        await actions.try_extract(session, picked["step"], add=True)
        assert len(await actions.frame(session)) > 1000
        await session.page.evaluate("document.body.style.height = '3000px'; window.scrollTo(0, 700)")
        meta, picture = await session.cast.page_map()  # the whole page, without moving where the person is
        assert meta["h"] >= 3000 and len(picture) > 500 and await session.page.evaluate("scrollY") == 700
        routine = session.routine()
        assert "digitada" not in str(routine) and "s3nha" not in str(routine["steps"])
        assert "{{params.usuario}}" in str(routine) and "{{params.senha}}" in str(routine)
        assert not [i for i in validate_routine(routine) if i.severity == "error"]
        await store.close(key)

    asyncio.run(scenario())


def test_picking_the_captcha_image_proposes_and_tries_the_step(monkeypatch) -> None:
    from webpilot_core import captcha
    from webpilot_core.studio import actions
    from webpilot_core.studio.service import open_studio
    from webpilot_core.studio.session import store

    async def fake_solve(image: bytes, service: str, secret=None, **_kw):
        assert image.startswith(b"\x89PNG") and service == "padrao"
        return {"text": "DZNL5R", "service": "webhook"}

    monkeypatch.setattr(captcha, "solve", fake_solve)
    pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    page = (f"<html><body><img id='cipCaptchaImg' src='data:image/png;base64,{pixel}' "
            "style='width:120px;height:40px'><input id='captcha'></body></html>")

    async def scenario() -> None:
        key = ("teste", "captcha")
        await open_studio(key, data_url(page))
        session = await store.get(key)
        box = await session.page.locator("#cipCaptchaImg").bounding_box()
        picked = await actions.pick(session, int(box["x"] + 5), int(box["y"] + 5))
        assert picked["step"]["action"] == "solve_captcha" and picked["preview"] == "DZNL5R"
        await store.close(key)

    asyncio.run(scenario())


def test_fill_as_captcha_solves_the_image_next_to_the_field(monkeypatch) -> None:
    from webpilot_core import captcha
    from webpilot_core.studio import actions
    from webpilot_core.studio.service import open_studio
    from webpilot_core.studio.session import store

    async def fake_solve(image: bytes, service: str, secret=None, **_kw):
        assert image.startswith(b"\x89PNG")
        return {"text": "ANJUSZ", "service": "webhook"}

    monkeypatch.setattr(captcha, "solve", fake_solve)
    pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    page = (f"<html><body><form><img src='data:image/png;base64,{pixel}' style='width:120px;height:40px'>"
            "<input id='captchaPanel:captcha'></form></body></html>")

    async def scenario() -> None:
        key = ("teste", "captcha-fill")
        await open_studio(key, data_url(page))
        session = await store.get(key)
        req = actions.StudioAction(action="fill", selector="[id='captchaPanel:captcha']", value_from="captcha")
        out = await actions.perform(session, req)
        assert "2 passos" in out["message"]
        assert [s["action"] for s in session.steps[-2:]] == ["solve_captcha", "fill"]
        assert session.steps[-1]["value"] == "{{vars.captcha}}"
        assert await session.page.input_value("[id='captchaPanel:captcha']") == "ANJUSZ"
        await store.close(key)

    asyncio.run(scenario())


def test_masked_field_gets_the_value_key_by_key() -> None:
    from webpilot_core.studio.service import open_studio
    from webpilot_core.studio.session import store
    # like old mask plugins: builds the value from key presses and wipes any value set at once
    page = """<html><body><input id='cpf'><script>
      const f = document.getElementById('cpf'); let keys = false;
      f.addEventListener('keydown', () => { keys = true; });
      f.addEventListener('input', () => { if (!keys) f.value = ''; keys = false;
        const d = f.value.replace(/\\D/g, ''); f.value = d.replace(/(\\d{3})(\\d{3})(\\d{3})(\\d{0,2})/, '$1.$2.$3-$4'); });
    </script></body></html>"""

    async def scenario() -> None:
        key = ("teste", "mascara")
        await open_studio(key, data_url(page))
        session = await store.get(key)
        await session.engine.fill("#cpf", "87230755034", 5000)
        assert await session.page.input_value("#cpf") == "872.307.550-34"
        await store.close(key)

    asyncio.run(scenario())


def test_try_extract_marks_what_it_read_and_never_reads_the_mark() -> None:
    from webpilot_core.studio import actions
    from webpilot_core.studio.service import open_studio
    from webpilot_core.studio.session import store
    page = "<html><body><table><tr><td>Produto</td><td>Valor</td></tr><tr><td>Cartão</td><td>368,34</td></tr></table></body></html>"

    async def scenario() -> None:
        key = ("teste", "destaque")
        await open_studio(key, data_url(page))
        session = await store.get(key)
        step = {"action": "extract_table", "selector": "table", "save_as": "margem"}
        first = await actions.try_extract(session, step)
        marks = await session.page.evaluate("[...document.querySelectorAll('#__webpilot_highlight > div')].map((e) => e.outerHTML.slice(0, 300))")
        assert len(marks) == 1 and "Testado: " in await session.page.inner_text("#__webpilot_highlight")
        again = await actions.try_extract(session, {"action": "extract_text", "selector": "body", "save_as": "t"})
        assert first["count"] >= 1 and "Testado" not in str(again["preview"])
        await store.close(key)

    asyncio.run(scenario())
