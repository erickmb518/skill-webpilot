# -*- coding: utf-8 -*-
"""
tests/test_review_fixes.py - What the 0.2.0 review fixed: browser guard (redirects, WebSockets, media), HTTP session
(cookies, connection per site, loops), shared browser connection, cached parsing and the run warnings.
"""
import asyncio
from typing import Any, Dict, List

import httpx
import pytest

from webpilot_core.engines import BrowserEngine, HttpEngine, make_engine
from webpilot_core.engines import browser_shared
from webpilot_core.engines.browser_guard import BrowserGuard
from webpilot_core.extract import page_text, parse
from webpilot_core.runner import execute_routine
from webpilot_core.safe_http import set_resolver
from tests.fakes import FakeRun

DNS = {"site.exemplo.com": ["93.184.216.34"], "outro.exemplo.com": ["93.184.216.34"],
       "evil.exemplo.com": ["93.184.216.35"], "interno.exemplo.com": ["10.0.0.9"]}


@pytest.fixture(autouse=True)
def dns():
    set_resolver(lambda host, port: DNS.get(host, [host]))
    yield
    set_resolver(None)


# -- browser guard ------------------------------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, status: int, location: str = "") -> None:
        self.status = status
        self.headers = {"location": location} if location else {}


class FakeRoute:
    def __init__(self, url: str, kind: str = "document", response: Any = None) -> None:
        self.request = type("Req", (), {"url": url, "resource_type": kind})()
        self._response = response or FakeResponse(200)
        self.outcome = ""

    async def continue_(self) -> None:
        self.outcome = "continued"

    async def abort(self, reason: str = "") -> None:
        self.outcome = f"aborted:{reason}"

    async def fetch(self, max_redirects: int = 20, timeout: float = 0) -> Any:
        assert max_redirects == 0
        return self._response

    async def fulfill(self, response: Any = None) -> None:
        self.outcome = f"fulfilled:{response.status}"


class FakeSocket:
    def __init__(self, url: str) -> None:
        self.url = url
        self.outcome = ""

    def connect_to_server(self) -> None:
        self.outcome = "connected"

    async def close(self, code: int = 0, reason: str = "") -> None:
        self.outcome = f"closed:{code}"


def handle(guard: BrowserGuard, route: FakeRoute) -> str:
    asyncio.run(guard.on_request(route))
    return route.outcome


def test_guard_blocks_redirect_to_internal_address_and_lets_public_redirect_through() -> None:
    guard = BrowserGuard(load_media=False)
    to_metadata = FakeRoute("https://site.exemplo.com/a", response=FakeResponse(302, "http://169.254.169.254/latest"))
    assert handle(guard, to_metadata) == "aborted:blockedbyclient"
    to_internal_name = FakeRoute("https://site.exemplo.com/b", response=FakeResponse(301, "https://interno.exemplo.com/"))
    assert handle(guard, to_internal_name) == "aborted:blockedbyclient"
    public = FakeRoute("https://site.exemplo.com/c", response=FakeResponse(302, "/d"))
    assert handle(guard, public) == "fulfilled:302"
    assert guard.blocked == 2


def test_guard_blocks_internal_requests_skips_media_and_passes_data() -> None:
    guard = BrowserGuard(load_media=False)
    assert handle(guard, FakeRoute("http://10.0.0.5/x", "xhr")) == "aborted:blockedbyclient"
    assert handle(guard, FakeRoute("https://site.exemplo.com/foto.jpg", "image")) == "aborted:blockedbyclient"
    assert handle(guard, FakeRoute("data:text/html,oi")) == "continued"
    assert (guard.blocked, guard.skipped_media) == (1, 1)
    loads = BrowserGuard(load_media=True)
    assert handle(loads, FakeRoute("https://site.exemplo.com/foto.jpg", "image")) == "fulfilled:200"


def test_guard_checks_websockets() -> None:
    guard = BrowserGuard(load_media=False)
    inside, outside = FakeSocket("ws://10.0.0.8:6379/"), FakeSocket("wss://site.exemplo.com/chat")
    asyncio.run(guard.on_websocket(inside))
    asyncio.run(guard.on_websocket(outside))
    assert (inside.outcome, outside.outcome, guard.blocked) == ("closed:1008", "connected", 1)


def test_media_loads_only_when_asked_or_with_screenshots() -> None:
    assert make_engine("browser", {}, [{"action": "click"}]).guard.load_media is False
    assert make_engine("browser", {}, [{"action": "screenshot"}]).guard.load_media is True
    assert make_engine("browser", {"load_images": True}, []).guard.load_media is True


# -- shared browser connection ------------------------------------------------------------------------------------

def test_browser_connection_is_shared_until_it_breaks(monkeypatch) -> None:
    connects: List[str] = []

    class Browser:
        def __init__(self) -> None:
            self.alive = True

        def is_connected(self) -> bool:
            return self.alive

        async def close(self) -> None:
            self.alive = False

    class Playwright:
        def __init__(self) -> None:
            self.chromium = self

        async def connect(self, address: str, timeout: int = 0) -> Browser:
            connects.append(address)
            return Browser()

        async def stop(self) -> None:
            return None

    class Starter:
        async def start(self) -> Playwright:
            return Playwright()

    import playwright.async_api as api
    monkeypatch.setattr(api, "async_playwright", lambda: Starter())

    async def scenario() -> None:
        first = await browser_shared.browser_for("ws://navegador:3000/")
        second = await browser_shared.browser_for("ws://navegador:3000/")
        assert first is second
        first.alive = False
        third = await browser_shared.browser_for("ws://navegador:3000/")
        assert third is not first
        await browser_shared.reset()

    asyncio.run(scenario())
    assert len(connects) == 2


# -- light engine session -----------------------------------------------------------------------------------------

def session_site() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        if host == "evil.exemplo.com":
            return httpx.Response(200, html=f"<p>{request.headers.get('cookie', 'sem cookie')}</p>")
        if request.url.path == "/lista":
            return httpx.Response(200, html="<div class='i'>A</div><a class='prox' href='/lista2'>></a>",
                                  headers={"set-cookie": "sessao=abc123; Path=/"})
        if request.headers.get("cookie") != "sessao=abc123":
            return httpx.Response(200, html="<p>Faça login</p>")
        return httpx.Response(200, html="<div class='i'>B</div><a class='prox' href='/lista'>volta</a>")
    return httpx.MockTransport(handler)


def test_light_engine_keeps_session_cookies_and_stops_on_loops() -> None:
    art = {"name": "S", "engine": "http", "start_url": "https://site.exemplo.com/lista", "steps": [
        {"action": "extract_list", "selector": "div.i", "fields": ["v = "], "save_as": "itens",
         "next_selector": "a.prox", "max_pages": 10}]}
    result = asyncio.run(execute_routine(FakeRun(art), lambda kind, options: HttpEngine(transport=session_site())))
    assert [r["v"] for r in result["rows"]] == ["A", "B"] and result["pages_visited"] == 2


def test_cookies_never_go_to_another_site() -> None:
    engine = HttpEngine(transport=session_site())

    async def scenario() -> str:
        await engine.open()
        await engine.goto("https://site.exemplo.com/lista", 5000)
        await engine.goto("https://evil.exemplo.com/", 5000)
        text = page_text(await engine.soup())
        await engine.close()
        return text

    assert asyncio.run(scenario()) == "sem cookie"


def test_cached_soup_is_not_changed_by_page_text_and_truncation_is_reported() -> None:
    soup = parse("<html><head><title>T</title><script>var x</script></head><body><p>Olá</p></body></html>")
    assert page_text(soup) == "Olá" and soup.find("script") is not None
    big = httpx.MockTransport(lambda r: httpx.Response(200, html="<p>" + "x" * (3 * 1024 * 1024 + 10) + "</p>"))
    art = {"name": "G", "engine": "http", "start_url": "https://site.exemplo.com/", "steps": [
        {"action": "extract_text", "selector": "p", "save_as": "t"}]}
    fake = FakeRun(art, {"params": [{"name": "cpff", "value": "1"}]})
    asyncio.run(execute_routine(fake, lambda kind, options: HttpEngine(transport=big)))
    warnings = [e[2] for e in fake.events if e[0] == "message" and e[1] == "warning"]
    assert any("cpff" in w for w in warnings) and any("3 MB" in w for w in warnings)


def test_http_engine_parses_each_page_once(monkeypatch) -> None:
    calls: Dict[str, int] = {"parse": 0}
    import webpilot_core.engines.http_engine as module
    real = module.parse

    def counting(html: str):
        calls["parse"] += 1
        return real(html)

    monkeypatch.setattr(module, "parse", counting)
    transport = httpx.MockTransport(lambda r: httpx.Response(200, html="<h1>T</h1><p class='a'>1</p>"))
    art = {"name": "P", "engine": "http", "start_url": "https://site.exemplo.com/", "steps": [
        {"action": "extract_text", "selector": "h1", "save_as": "t"},
        {"action": "extract_text", "selector": "p.a", "save_as": "a"},
        {"action": "assert", "contains": "T"}]}
    asyncio.run(execute_routine(FakeRun(art), lambda kind, options: HttpEngine(transport=transport)))
    assert calls["parse"] == 1


def test_browser_engine_reports_blocked_count_from_guard() -> None:
    engine = BrowserEngine()
    engine.guard.blocked = 3
    assert engine.blocked == 3
