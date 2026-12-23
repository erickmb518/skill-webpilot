# -*- coding: utf-8 -*-
"""
webpilot_core/engines/browser_engine.py - Real browser engine, connected to a remote browser server.

The hosted plugin cannot carry a browser (wheels only, 64 MB per written file), so it connects to the browser server
of the platform at ``BROWSER_WS_ENDPOINT`` (plugin secret declared in ``nexstudio-hosting.json``; the plugin client
version must be compatible with the server's). The connection is shared by the runs of the process
(``browser_shared``); each run has its own context, guarded by ``BrowserGuard`` (public addresses only, redirects and
WebSockets included). The parsed page is cached until the next action and parsed off the event loop.
"""
import asyncio
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from webpilot_core.engines import browser_shared
from webpilot_core.engines.base import DEFAULT_VIEWPORTS, FileOut
from webpilot_core.engines.browser_guard import BrowserGuard
from webpilot_core.errors import PilotError, selector_not_found
from webpilot_core.extract import parse
from webpilot_core.proxy import Proxy, proxy_failure
from webpilot_core.safe_http import USER_AGENT, resolve_public_async

ENDPOINT_ENV = "BROWSER_WS_ENDPOINT"
MAX_FILE_BYTES = 20 * 1024 * 1024
PAGE_CHANGE_TIMEOUT_MS = 15_000
# Signature of a list: count plus the text of its first and last items; it changes when a page of results changes.
_LIST_SIGNATURE = ("function sig(sel) { const els = document.querySelectorAll(sel); if (!els.length) return '0';"
                   " return els.length + '|' + (els[0].innerText || '').slice(0, 200) + '|'"
                   " + (els[els.length - 1].innerText || '').slice(0, 200); }")


def endpoint() -> str:
    """Address of the browser server, or a structured error when the operator did not configure it."""
    value = (os.environ.get(ENDPOINT_ENV) or "").strip()
    if not value.startswith(("ws://", "wss://")):
        raise PilotError("BROWSER_NOT_CONFIGURED", "O motor Navegador não está disponível nesta instalação.",
                         f"O endereço do servidor de navegador ({ENDPOINT_ENV}) não foi configurado.",
                         "Use o motor Leve para páginas sem login, ou peça ao administrador para configurar o "
                         "servidor de navegador da habilidade.")
    return value


class BrowserEngine:
    """Engine driving a page of the remote browser."""

    def __init__(self, viewport: str = "desktop", load_media: bool = False, proxy: Optional[Proxy] = None) -> None:
        self.proxy = proxy
        self.url = ""
        self.pages_visited = 0
        self.notes: List[str] = []
        self.guard = BrowserGuard(load_media, via_proxy=proxy is not None)
        self._viewport = DEFAULT_VIEWPORTS.get(viewport, DEFAULT_VIEWPORTS["desktop"])
        self._context: Any = None
        self._page: Any = None
        self._soup: Optional[BeautifulSoup] = None

    @property
    def blocked(self) -> int:
        """Requests of the page cut by the address guard."""
        return self.guard.blocked

    async def open(self) -> None:
        address = endpoint()
        try:
            browser = await browser_shared.browser_for(address)
            width, height = self._viewport
            self._context = await browser.new_context(viewport={"width": width, "height": height},
                                                      user_agent=USER_AGENT, accept_downloads=True,
                                                      locale="pt-BR", service_workers="block",
                                                      **({"proxy": self.proxy.for_browser()} if self.proxy else {}))
            await self._context.route("**/*", self.guard.on_request)
            await self._context.route_web_socket("**/*", self.guard.on_websocket)
            self._page = await self._context.new_page()
        except Exception as exc:  # noqa: BLE001 - connection or version mismatch with the browser server
            await self.close()
            await browser_shared.reset()
            raise PilotError("BROWSER_UNAVAILABLE", "Não foi possível abrir o navegador.",
                             f"O servidor de navegador não aceitou a conexão ({type(exc).__name__}).",
                             "Tente de novo em instantes; se persistir, avise o administrador da habilidade.") from None

    async def close(self) -> None:
        if self._context is not None:
            try:
                await self._context.close()
            except Exception:  # noqa: BLE001 - best effort on shutdown
                pass
        self._context = self._page = self._soup = None

    def _changed(self) -> None:
        self._soup = None

    async def _settle(self, timeout_ms: int) -> None:
        try:
            await self._page.wait_for_load_state("domcontentloaded", timeout=min(timeout_ms, 10_000))
        except Exception:  # noqa: BLE001 - the page may not navigate after a click; that is fine
            pass
        self.url = self._page.url

    async def goto(self, url: str, timeout_ms: int) -> None:
        if not url.lower().startswith("data:"):
            await resolve_public_async(url)
        self._changed()
        try:
            response = await self._page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
        except Exception as exc:  # noqa: BLE001 - timeouts and network errors of the page
            text = str(exc)
            if self.proxy is not None and (self.guard.failure or "ERR_PROXY" in text or "ERR_TUNNEL" in text):
                reason = self.guard.failure or next((w for w in text.split() if w.startswith("net::ERR_")), "")
                raise proxy_failure(self.proxy, reason or "sem resposta") from None
            raise PilotError("SITE_UNREACHABLE", f"A página '{url[:200]}' não abriu.",
                             f"O navegador não conseguiu carregar a página ({type(exc).__name__}).",
                             "Confira o endereço e aumente o tempo limite nas opções, se o site for lento.") from None
        if response is not None and response.status == 407 and self.proxy is not None:
            raise proxy_failure(self.proxy, "usuário ou senha recusados, erro 407")
        if response is not None and response.status in (401, 403, 429):
            raise PilotError("SITE_REFUSED", f"O site '{url[:200]}' recusou o acesso (erro {response.status}).",
                             "O site bloqueia acessos vindos do servidor do Web Pilot (proteção contra robôs ou "
                             "bloqueio de rede). Abrir no seu navegador pode funcionar e aqui não.",
                             "Peça ao responsável pelo site que libere o acesso automatizado a partir deste "
                             "servidor; o Web Pilot não contorna bloqueios de sites.")
        if response is not None and response.status >= 400:
            raise PilotError("SITE_UNREACHABLE", f"A página '{url[:200]}' respondeu com erro {response.status}.",
                             "O site recusou o pedido ou a página não existe.", "Confira o endereço no navegador.")
        self.url = self._page.url
        self.pages_visited += 1

    async def soup(self) -> BeautifulSoup:
        if self._soup is None:
            self._soup = await asyncio.to_thread(parse, await self._page.content())
        return self._soup

    async def _act(self, selector: str, action: Any) -> None:
        self._changed()
        try:
            await action()
        except PilotError:
            raise
        except Exception as exc:  # noqa: BLE001 - Playwright timeout or element problem
            raise selector_not_found(selector, f"O navegador não achou ou não conseguiu usar o elemento "
                                               f"({type(exc).__name__}).") from None

    async def click(self, selector: str, timeout_ms: int) -> None:
        await self._act(selector, lambda: self._page.click(selector, timeout=timeout_ms))
        await self._settle(timeout_ms)

    async def fill(self, selector: str, value: str, timeout_ms: int) -> None:
        """Fill the field; a field with an input mask (CPF, phone, date) that rejects it gets the value key by key."""
        await self._act(selector, lambda: self._page.fill(selector, value, timeout=timeout_ms))
        if await self._kept(selector, value):
            return

        async def type_keys() -> None:
            field = self._page.locator(selector).first
            await field.fill("", timeout=timeout_ms)
            await field.press_sequentially(value, delay=25, timeout=timeout_ms)
        await self._act(selector, type_keys)

    async def _kept(self, selector: str, value: str) -> bool:
        """The field shows the value (ignoring the mask's dots and dashes)."""
        try:
            shown = await self._page.locator(selector).first.input_value(timeout=2000)
        except Exception:  # noqa: BLE001 - not an input (contenteditable): nothing to compare
            return True
        letters = lambda text: [c for c in text if c.isalnum()]  # noqa: E731
        return letters(shown) == letters(value)

    async def select(self, selector: str, value: str, timeout_ms: int) -> None:
        async def choose() -> None:
            try:
                await self._page.select_option(selector, value=value, timeout=timeout_ms)
            except Exception:  # noqa: BLE001 - try the visible text of the option
                await self._page.select_option(selector, label=value, timeout=timeout_ms)
        await self._act(selector, choose)

    async def press(self, key: str, selector: Optional[str], timeout_ms: int) -> None:
        if selector:
            await self._act(selector, lambda: self._page.press(selector, key, timeout=timeout_ms))
        else:
            self._changed()
            await self._page.keyboard.press(key)
        await self._settle(timeout_ms)

    async def wait_for(self, selector: str, state: str, timeout_ms: int) -> None:
        await self._act(selector, lambda: self._page.wait_for_selector(selector, state=state, timeout=timeout_ms))

    async def scroll(self, amount: int) -> None:
        self._changed()
        await self._page.mouse.wheel(0, amount or 800)
        await asyncio.sleep(0.3)

    async def element_image(self, selector: str, timeout_ms: int) -> bytes:
        """PNG of one element (the captcha image), as the page shows it now."""
        shot: Dict[str, bytes] = {}

        async def take() -> None:
            shot["png"] = await self._page.locator(selector).first.screenshot(type="png", timeout=timeout_ms)
        await self._act(selector, take)
        return shot["png"]

    async def screenshot(self) -> bytes:
        return await self._page.screenshot(full_page=True, type="png")

    async def follow(self, selector: str, timeout_ms: int, watch: str = "") -> bool:
        """
        Go to the next page of a list. With ``watch`` (the list selector) it waits until the list really changes, so
        pages that swap results without navigating are not read twice; no change in time ends the pagination.
        """
        element = await self._page.query_selector(selector)
        if element is None or not await element.is_visible() or await element.is_disabled():
            return False
        before_url = self._page.url
        before = await self._page.evaluate(f"({_LIST_SIGNATURE})", watch) if watch else ""
        self._changed()
        await element.click(timeout=timeout_ms)
        await self._settle(timeout_ms)
        if watch:
            try:
                await self._page.wait_for_function(f"([sel, prev]) => ({_LIST_SIGNATURE})(sel) !== prev",
                                                   arg=[watch, before], timeout=min(timeout_ms, PAGE_CHANGE_TIMEOUT_MS))
            except Exception:  # noqa: BLE001 - the list did not change: last page
                self.notes.append("A lista não mudou depois de Próxima Página; a paginação terminou ali.")
                return False
        if self._page.url != before_url or watch:
            self.pages_visited += 1
        return True

    async def download(self, selector: str, timeout_ms: int) -> FileOut:
        self._changed()
        try:
            async with self._page.expect_download(timeout=timeout_ms) as info:
                await self._page.click(selector, timeout=timeout_ms)
            item = await info.value
        except Exception as exc:  # noqa: BLE001 - no download started
            raise selector_not_found(selector, f"O clique não iniciou um download ({type(exc).__name__}).") from None
        too_big = PilotError("CONTENT_TOO_LARGE", "O arquivo baixado passa do limite de 20 MB.",
                             "O arquivo é maior que o permitido para uma execução.",
                             "Baixe um arquivo menor ou filtre a exportação no site.")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "download.bin"
            try:
                await item.save_as(str(path))
            except OSError:  # the hosting caps each written file (64 MB): the write fails before finishing
                raise too_big from None
            if path.stat().st_size > MAX_FILE_BYTES:
                raise too_big
            data = path.read_bytes()
        name = (item.suggested_filename or "arquivo").replace("/", "_").replace("\\", "_")[:150]
        return FileOut(name, data, "application/octet-stream")
