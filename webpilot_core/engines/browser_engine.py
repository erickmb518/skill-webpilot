# -*- coding: utf-8 -*-
"""
webpilot_core/engines/browser_engine.py - Real browser engine, connected to a remote browser server.

The hosted plugin cannot carry a browser (wheels only, 64 MB per written file), so it connects to the browser server
of the platform at ``BROWSER_WS_ENDPOINT`` (plugin secret declared in ``nexstudio-hosting.json``; the plugin client
version must match the server's). Every request the page makes passes the same public-address guard as the HTTP
engine: requests to internal addresses are aborted. Each run gets its own browser context, closed at the end.
"""
import asyncio
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from bs4 import BeautifulSoup

from webpilot_core.engines.base import DEFAULT_VIEWPORTS, FileOut
from webpilot_core.errors import PilotError, selector_not_found
from webpilot_core.extract import parse
from webpilot_core.safe_http import USER_AGENT, resolve_public_async

ENDPOINT_ENV = "BROWSER_WS_ENDPOINT"
MAX_FILE_BYTES = 20 * 1024 * 1024
_PASS_SCHEMES = ("data:", "blob:", "about:")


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
    """Engine driving a remote browser page."""

    def __init__(self, viewport: str = "desktop") -> None:
        self.url = ""
        self.pages_visited = 0
        self._viewport = DEFAULT_VIEWPORTS.get(viewport, DEFAULT_VIEWPORTS["desktop"])
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._hosts: Dict[str, bool] = {}
        self.blocked = 0

    async def open(self) -> None:
        address = endpoint()
        try:
            from playwright.async_api import async_playwright
        except ImportError:  # pragma: no cover - listed in requirements.txt
            raise PilotError("BROWSER_UNAVAILABLE", "O motor Navegador não pôde ser carregado.",
                             "O componente de navegador do plugin não está instalado.",
                             "Reinstale a habilidade; se persistir, avise quem mantém o plugin.") from None
        try:
            self._pw = await async_playwright().start()
            self._browser = await self._pw.chromium.connect(address, timeout=20_000)
            width, height = self._viewport
            self._context = await self._browser.new_context(viewport={"width": width, "height": height},
                                                            user_agent=USER_AGENT, accept_downloads=True,
                                                            locale="pt-BR", service_workers="block")
            await self._context.route("**/*", self._guard)
            self._page = await self._context.new_page()
        except PilotError:
            raise
        except Exception as exc:  # noqa: BLE001 - connection or version mismatch with the browser server
            await self.close()
            raise PilotError("BROWSER_UNAVAILABLE", "Não foi possível abrir o navegador.",
                             f"O servidor de navegador não aceitou a conexão ({type(exc).__name__}).",
                             "Tente de novo em instantes; se persistir, avise o administrador da habilidade.") from None

    async def close(self) -> None:
        for closer in (self._context, self._browser):
            if closer is not None:
                try:
                    await closer.close()
                except Exception:  # noqa: BLE001 - best effort on shutdown
                    pass
        if self._pw is not None:
            try:
                await self._pw.stop()
            except Exception:  # noqa: BLE001
                pass
        self._pw = self._browser = self._context = self._page = None

    async def _allowed(self, url: str) -> bool:
        if url.startswith(_PASS_SCHEMES):
            return True
        key = url.split("/", 3)[2] if "://" in url else url
        if key not in self._hosts:
            try:
                await resolve_public_async(url)
                self._hosts[key] = True
            except PilotError:
                self._hosts[key] = False
        return self._hosts[key]

    async def _guard(self, route: Any) -> None:
        if await self._allowed(route.request.url):
            await route.continue_()
        else:
            self.blocked += 1
            await route.abort("blockedbyclient")

    async def _settle(self, timeout_ms: int) -> None:
        try:
            await self._page.wait_for_load_state("domcontentloaded", timeout=min(timeout_ms, 10_000))
        except Exception:  # noqa: BLE001 - the page may not navigate after a click; that is fine
            pass
        self.url = self._page.url

    async def goto(self, url: str, timeout_ms: int) -> None:
        if not url.lower().startswith("data:"):
            await resolve_public_async(url)
        try:
            response = await self._page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
        except Exception as exc:  # noqa: BLE001 - timeouts and network errors of the page
            raise PilotError("SITE_UNREACHABLE", f"A página '{url[:200]}' não abriu.",
                             f"O navegador não conseguiu carregar a página ({type(exc).__name__}).",
                             "Confira o endereço e aumente o tempo limite nas opções, se o site for lento.") from None
        if response is not None and response.status >= 400:
            raise PilotError("SITE_UNREACHABLE", f"A página '{url[:200]}' respondeu com erro {response.status}.",
                             "O site recusou o pedido ou a página não existe.", "Confira o endereço no navegador.")
        self.url = self._page.url
        self.pages_visited += 1

    async def soup(self) -> BeautifulSoup:
        return parse(await self._page.content())

    async def _act(self, selector: str, timeout_ms: int, action: Any) -> None:
        try:
            await action()
        except PilotError:
            raise
        except Exception as exc:  # noqa: BLE001 - Playwright timeout or element problem
            raise selector_not_found(selector, f"O navegador não achou ou não conseguiu usar o elemento "
                                               f"({type(exc).__name__}).") from None

    async def click(self, selector: str, timeout_ms: int) -> None:
        await self._act(selector, timeout_ms, lambda: self._page.click(selector, timeout=timeout_ms))
        await self._settle(timeout_ms)

    async def fill(self, selector: str, value: str, timeout_ms: int) -> None:
        await self._act(selector, timeout_ms, lambda: self._page.fill(selector, value, timeout=timeout_ms))

    async def select(self, selector: str, value: str, timeout_ms: int) -> None:
        async def choose() -> None:
            try:
                await self._page.select_option(selector, value=value, timeout=timeout_ms)
            except Exception:  # noqa: BLE001 - try the visible text of the option
                await self._page.select_option(selector, label=value, timeout=timeout_ms)
        await self._act(selector, timeout_ms, choose)

    async def press(self, key: str, selector: Optional[str], timeout_ms: int) -> None:
        if selector:
            await self._act(selector, timeout_ms, lambda: self._page.press(selector, key, timeout=timeout_ms))
        else:
            await self._page.keyboard.press(key)
        await self._settle(timeout_ms)

    async def wait_for(self, selector: str, state: str, timeout_ms: int) -> None:
        await self._act(selector, timeout_ms,
                        lambda: self._page.wait_for_selector(selector, state=state, timeout=timeout_ms))

    async def scroll(self, amount: int) -> None:
        await self._page.mouse.wheel(0, amount or 800)
        await asyncio.sleep(0.3)

    async def screenshot(self) -> bytes:
        return await self._page.screenshot(full_page=True, type="png")

    async def follow(self, selector: str, timeout_ms: int) -> bool:
        element = await self._page.query_selector(selector)
        if element is None or not await element.is_visible() or await element.is_disabled():
            return False
        before = self._page.url
        await element.click(timeout=timeout_ms)
        await self._settle(timeout_ms)
        if self._page.url != before:
            self.pages_visited += 1
        return True

    async def download(self, selector: str, timeout_ms: int) -> FileOut:
        try:
            async with self._page.expect_download(timeout=timeout_ms) as info:
                await self._page.click(selector, timeout=timeout_ms)
            item = await info.value
        except Exception as exc:  # noqa: BLE001 - no download started
            raise selector_not_found(selector, f"O clique não iniciou um download ({type(exc).__name__}).") from None
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "download.bin"
            await item.save_as(str(path))
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                raise PilotError("CONTENT_TOO_LARGE", "O arquivo baixado passa do limite de 20 MB.",
                                 f"Ele tem {size} bytes.", "Baixe um arquivo menor ou filtre a exportação no site.")
            data = path.read_bytes()
        name = (item.suggested_filename or "arquivo").replace("/", "_").replace("\\", "_")[:150]
        return FileOut(name, data, "application/octet-stream")
