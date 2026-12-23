# -*- coding: utf-8 -*-
"""
tests/test_proxy.py - The company proxy (``WEB_PROXY``): parsing without leaking the password, the public-address
rule, both engines really going through it, a wrong password (407) and a proxy that is down.
"""
import asyncio
import os
import socket
from typing import Iterator

import pytest

from tests.proxy_server import TestProxy
from webpilot_core.engines import BrowserEngine, HttpEngine
from webpilot_core.errors import PilotError
from webpilot_core.proxy import Proxy, parse_proxy, proxy_from
from webpilot_core.safe_http import set_resolver

SITE = "http://site.test/pagina"


@pytest.fixture(autouse=True)
def public_names() -> Iterator[None]:
    set_resolver(lambda host, port: ["93.184.216.34"] if host == "site.test" else [host])
    yield
    set_resolver(None)


def _local(port: int, user: str = "", password: str = "") -> Proxy:
    return Proxy("http", "127.0.0.1", port, user, password)


def test_parse_proxy_and_never_echo_the_password() -> None:
    assert parse_proxy("") is None and parse_proxy("   ") is None
    proxy = parse_proxy("http://ana%40cbr:s%3Anha@proxy.empresa.com.br:3128")
    assert (proxy.host, proxy.port, proxy.username, proxy.password) == ("proxy.empresa.com.br", 3128, "ana@cbr", "s:nha")
    assert proxy.label == "proxy.empresa.com.br:3128" and "s:nha" not in proxy.label
    assert proxy.for_browser() == {"server": "http://proxy.empresa.com.br:3128", "bypass": "<-loopback>",
                                   "username": "ana@cbr", "password": "s:nha"}
    assert proxy.for_http() == "http://ana%40cbr:s%3Anha@proxy.empresa.com.br:3128"
    assert parse_proxy("proxy.empresa.com.br").port == 3128
    for bad in ("socks5://u:segredo@p.com:1080", "http://u:segredo@p.com:99999", "http://u:segredo@p.com/caminho"):
        with pytest.raises(PilotError) as err:
            parse_proxy(bad)
        assert err.value.code == "INVALID_PROXY" and "segredo" not in str(err.value.as_answer())


def test_password_field_goes_as_typed() -> None:
    async def no_check(proxy: Proxy) -> None:
        return None

    keys = {"WEB_PROXY": "http://joao@cbr@proxy.empresa.com.br:8080", "WEB_PROXY_PASSWORD": "Cbr@2026#/:"}
    proxy = asyncio.run(proxy_from(keys.get, check=no_check))
    assert (proxy.username, proxy.password) == ("joao@cbr", "Cbr@2026#/:")
    assert proxy.for_http() == "http://joao%40cbr:Cbr%402026%23%2F%3A@proxy.empresa.com.br:8080"
    written = {"WEB_PROXY": "http://joao:antiga@proxy.empresa.com.br:8080", "WEB_PROXY_PASSWORD": "nova"}
    assert asyncio.run(proxy_from(written.get, check=no_check)).password == "nova"  # the field wins
    for bad in ({"WEB_PROXY_PASSWORD": "segredo"}, {"WEB_PROXY": "proxy.empresa.com.br", "WEB_PROXY_PASSWORD": "segredo"}):
        with pytest.raises(PilotError) as err:
            asyncio.run(proxy_from(bad.get, check=no_check))
        assert err.value.code == "INVALID_PROXY" and "segredo" not in str(err.value.as_answer())


def test_proxy_must_be_a_public_address() -> None:
    with pytest.raises(PilotError) as err:
        asyncio.run(proxy_from({"WEB_PROXY": "http://u:p@127.0.0.1:3128"}.get))
    assert err.value.code == "PROXY_NOT_ALLOWED"
    assert asyncio.run(proxy_from({}.get)) is None and asyncio.run(proxy_from(None)) is None


def test_operator_can_allow_one_local_proxy_for_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    keys = {"WEB_PROXY": "http://webpilot@127.0.0.1:3128", "WEB_PROXY_PASSWORD": "x"}.get
    monkeypatch.setenv("WEBPILOT_DEV_PROXY", "127.0.0.1:3128")
    assert asyncio.run(proxy_from(keys)).port == 3128
    other = {"WEB_PROXY": "http://127.0.0.1:3129"}.get  # only the exact host:port allowed
    with pytest.raises(PilotError):
        asyncio.run(proxy_from(other))


def _http_title(proxy: Proxy) -> str:
    async def scenario() -> str:
        engine = HttpEngine(proxy=proxy)
        await engine.open()
        try:
            await engine.goto(SITE, 5000)
            return (await engine.soup()).title.get_text()
        finally:
            await engine.close()
    return asyncio.run(scenario())


def test_http_engine_goes_through_the_proxy_with_its_password() -> None:
    with TestProxy() as plain:
        assert _http_title(_local(plain.port)) == "Pela Empresa"
        assert plain.seen == ["GET http://site.test/pagina HTTP/1.1"]  # asked by name, through the proxy
    with TestProxy(auth=("ana", "certa")) as guarded:
        assert _http_title(_local(guarded.port, "ana", "certa")) == "Pela Empresa"
        with pytest.raises(PilotError) as err:
            _http_title(_local(guarded.port, "ana", "errada"))
        assert err.value.code == "PROXY_FAILED" and "407" in err.value.why and "errada" not in str(err.value.as_answer())


def test_proxy_down_is_a_clear_error_and_never_a_direct_access() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]  # closed right after: nothing listens there
    with pytest.raises(PilotError) as err:
        _http_title(_local(port))
    assert err.value.code == "PROXY_FAILED"


@pytest.mark.skipif(not os.environ.get("BROWSER_WS_ENDPOINT"), reason="sem servidor de navegador")
def test_browser_engine_goes_through_the_proxy() -> None:
    async def scenario(proxy: Proxy) -> str:
        engine = BrowserEngine(proxy=proxy)
        await engine.open()
        try:
            await engine.goto(SITE, 10000)
            return await engine._page.title()
        finally:
            await engine.close()

    with TestProxy(auth=("ana", "certa")) as guarded:
        assert asyncio.run(scenario(_local(guarded.port, "ana", "certa"))) == "Pela Empresa"
        assert "GET http://site.test/pagina HTTP/1.1" in guarded.seen  # the browser itself talks to the proxy
        with pytest.raises(PilotError) as err:
            asyncio.run(scenario(_local(guarded.port, "ana", "errada")))
        assert err.value.code == "PROXY_FAILED"


@pytest.mark.skipif(not os.environ.get("BROWSER_WS_ENDPOINT"), reason="sem servidor de navegador")
def test_browser_redirect_to_loopback_goes_to_the_proxy_never_direct() -> None:
    async def scenario(proxy: Proxy) -> None:
        engine = BrowserEngine(proxy=proxy)
        await engine.open()
        try:
            await engine.goto("http://site.test/pular", 10000)
        except PilotError:
            pass
        finally:
            await engine.close()

    with TestProxy() as plain:
        asyncio.run(scenario(_local(plain.port)))
        assert any("127.0.0.1:8000" in line for line in plain.seen), plain.seen  # the proxy decides, not the server
