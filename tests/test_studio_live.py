# -*- coding: utf-8 -*-
"""
tests/test_studio_live.py - The studio against a real browser server (skipped without ``BROWSER_WS_ENDPOINT``).

    BROWSER_WS_ENDPOINT=ws://127.0.0.1:3999/ .venv/bin/python -m pytest -q tests/test_studio_live.py
"""
import asyncio
import os

import pytest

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

    secret = {"SITE_USER": "ana", "SITE_PASSWORD": "s3nha"}.get

    async def scenario() -> None:
        key = ("teste", "live")
        await open_studio(key, data_url(LOGIN), secret=secret)
        session = await store.get(key)
        seen = await actions.look(session)
        assert any("#user" in line for line in seen["lines"])
        await actions.perform(session, StudioAction(action="fill", selector="#user", value_from="SITE_USER"), secret)
        await actions.perform(session, StudioAction(action="fill", selector="#pass", value="digitada"), secret)
        await session.page.focus("#user")
        await actions.perform(session, StudioAction(action="type", text="x"), secret)
        typed = await actions.perform(session, StudioAction(action="commit_typing"), secret)
        assert typed["step"] is None and "anax" not in str(session.steps)  # the login typed into is never recorded
        assert len([s for s in session.steps if s["selector"] == "#user"]) == 1
        await actions.perform(session, StudioAction(action="click", selector="#go"), secret)
        box = await session.page.locator("b.nome").first.bounding_box()
        picked = await actions.pick(session, int(box["x"] + 2), int(box["y"] + 2))
        assert picked["count"] == 3 and picked["preview"][0] == {"nome": "A"}
        await actions.try_extract(session, picked["step"], add=True)
        assert len(await actions.frame(session)) > 1000
        await session.page.evaluate("document.body.style.height = '3000px'; window.scrollTo(0, 700)")
        meta, picture = await session.cast.page_map()  # the whole page, without moving where the person is
        assert meta["h"] >= 3000 and len(picture) > 500 and await session.page.evaluate("scrollY") == 700
        routine = session.routine()
        assert "digitada" not in str(routine) and "{{secrets.SITE_PASSWORD}}" in str(routine)
        assert not [i for i in validate_routine(routine) if i.severity == "error"]
        await store.close(key)

    asyncio.run(scenario())
