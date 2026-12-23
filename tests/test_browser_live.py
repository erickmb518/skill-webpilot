# -*- coding: utf-8 -*-
"""
tests/test_browser_live.py - The browser engine against a real browser server (skipped without one).

Run with a local server:  playwright run-server --port 3999  and  BROWSER_WS_ENDPOINT=ws://127.0.0.1:3999/ pytest
The page is a ``data:`` URL: no internet needed. It checks JavaScript, typing, clicking, screenshots, downloads and
that a request of the page to an internal address is cut by the guard.
"""
import asyncio
import os

import pytest

from webpilot_core.engines import BrowserEngine
from webpilot_core.runner import execute_routine
from tests.fakes import FakeRun, data_url

pytestmark = pytest.mark.skipif(not os.environ.get("BROWSER_WS_ENDPOINT"), reason="sem servidor de navegador")

PAGE = """<html><body>
<img src="http://127.0.0.1:9/espiao.png"><script src="http://127.0.0.1:9/espiao.js"></script>
<input id="q"><button id="go" onclick="document.getElementById('out').textContent='Busca: '+document.getElementById('q').value;
var ul=document.getElementById('lista');['A','B'].forEach(function(t){var li=document.createElement('li');li.className='r';li.textContent=t;ul.appendChild(li);});">Buscar</button>
<p id="out"></p><ul id="lista"></ul>
<a id="baixar" href="data:text/plain;base64,b2xhIG11bmRv" download="ola.txt">baixar</a>
</body></html>"""


def test_real_browser_runs_javascript_and_blocks_internal_requests() -> None:
    engine = BrowserEngine()
    art = {"name": "Ao Vivo", "engine": "browser", "start_url": data_url(PAGE),
           "params": [{"name": "termo", "required": True}], "steps": [
               {"action": "fill", "selector": "#q", "value": "{{params.termo}}"},
               {"action": "click", "selector": "#go"},
               {"action": "wait_for", "selector": "li.r"},
               {"action": "assert", "selector": "#out", "contains": "Busca: caneta"},
               {"action": "extract_list", "selector": "li.r", "fields": ["texto = @class", "nome = "],
                "save_as": "itens"},
               {"action": "screenshot"},
               {"action": "download", "selector": "#baixar", "save_as": "arquivo"}]}
    fake = FakeRun(art, {"params": [{"name": "termo", "value": "caneta"}]})
    result = asyncio.run(execute_routine(fake, lambda kind, options: engine))
    assert result["row_count"] == 2
    assert fake.files["ola.txt"] == b"ola mundo" and fake.files["captura.png"].startswith(b"\x89PNG")
    assert engine.blocked >= 1
