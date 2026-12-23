# -*- coding: utf-8 -*-
"""
webpilot_core/engines/http_engine.py - Light engine: downloads pages with the guarded session and reads the HTML.

No JavaScript runs. Navigation is ``goto`` and following links (pagination and downloads read the ``href`` of the
element). One ``SafeSession`` per run keeps connections and cookies, so sites that start a session on the first page
keep it on the next ones. Each page is parsed once, off the event loop. Interactive actions are refused by the
validator before a run starts; if one gets here it is an error.
"""
import asyncio
from typing import List, Optional, Set
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from webpilot_core.engines.base import FileOut
from webpilot_core.errors import PilotError, selector_not_found
from webpilot_core.extract import parse, select
from webpilot_core.http_session import SafeSession
from webpilot_core.proxy import Proxy

MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_FILE_BYTES = 20 * 1024 * 1024
PAGE_TYPES = ("text/html", "application/xhtml+xml", "text/plain", "text/xml", "application/xml")


class HttpEngine:
    """Engine without a browser, for static pages."""

    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None, proxy: Optional[Proxy] = None) -> None:
        self.proxy = proxy
        self.url = ""
        self.pages_visited = 0
        self.notes: List[str] = []
        self._html = ""
        self._soup: Optional[BeautifulSoup] = None
        self._visited: Set[str] = set()
        self._transport = transport
        self._session: Optional[SafeSession] = None

    async def open(self) -> None:
        self._session = SafeSession(self._transport, self.proxy)

    async def close(self) -> None:
        if self._session is not None:
            await self._session.aclose()
            self._session = None

    def _http(self) -> SafeSession:
        if self._session is None:
            self._session = SafeSession(self._transport, self.proxy)
        return self._session

    async def goto(self, url: str, timeout_ms: int) -> None:
        page = await self._http().get(url, max_bytes=MAX_PAGE_BYTES, truncate=True, timeout=timeout_ms / 1000)
        if page.content_type not in PAGE_TYPES:
            raise PilotError("NOT_A_PAGE", f"O endereço '{url[:200]}' não é uma página (veio {page.content_type}).",
                             "Abrir Página espera uma página da web, não um arquivo.",
                             "Para guardar arquivos, use o passo Baixar Arquivo a partir do link.")
        if page.truncated:
            self.notes.append(f"A página {page.final_url[:120]} passa de 3 MB e foi lida só até esse limite.")
        self._html = page.text()
        self._soup = None
        self.url = page.final_url if not url.lower().startswith("data:") else "about:blank"
        self._visited.add(self.url)
        self.pages_visited += 1

    async def soup(self) -> BeautifulSoup:
        if not self.pages_visited:
            raise PilotError("NO_PAGE_OPEN", "Nenhuma página está aberta.", "A rotina ainda não abriu um endereço.",
                             "Preencha o Endereço Inicial ou ponha um passo Abrir Página antes.")
        if self._soup is None:
            self._soup = await asyncio.to_thread(parse, self._html)
        return self._soup

    async def _href(self, selector: str) -> Optional[str]:
        found = select(await self.soup(), selector)
        if not found:
            return None
        href = found[0].get("href") or found[0].get("data-href")
        if not href or str(href).startswith(("#", "javascript:")):
            return None
        if not self.url.startswith("http"):
            return str(href) if str(href).startswith("http") else None
        return urljoin(self.url, str(href))

    async def follow(self, selector: str, timeout_ms: int, watch: str = "") -> bool:
        """Follow the next-page link; a link back to a page already read ends the pagination (no loops)."""
        target = await self._href(selector)
        if not target or target in self._visited:
            return False
        await self.goto(target, timeout_ms)
        return True

    async def download(self, selector: str, timeout_ms: int) -> FileOut:
        target = await self._href(selector)
        if not target:
            raise selector_not_found(selector, "No motor leve o download lê o link (href) do elemento, e ele não "
                                               "tem um link para arquivo.")
        got = await self._http().get(target, max_bytes=MAX_FILE_BYTES, truncate=False, timeout=timeout_ms / 1000)
        return FileOut(got.filename, got.content, got.content_type or "application/octet-stream")

    def _browser_only(self) -> PilotError:
        return PilotError("STEP_NEEDS_BROWSER", "Este passo só funciona com o motor Navegador.",
                          "O motor leve não clica nem preenche: ele só lê páginas.",
                          "Troque o motor da rotina para Navegador.")

    async def click(self, selector: str, timeout_ms: int) -> None:
        raise self._browser_only()

    async def element_image(self, selector: str, timeout_ms: int) -> bytes:
        raise self._browser_only()

    async def fill(self, selector: str, value: str, timeout_ms: int) -> None:
        raise self._browser_only()

    async def select(self, selector: str, value: str, timeout_ms: int) -> None:
        raise self._browser_only()

    async def press(self, key: str, selector: Optional[str], timeout_ms: int) -> None:
        raise self._browser_only()

    async def wait_for(self, selector: str, state: str, timeout_ms: int) -> None:
        raise self._browser_only()

    async def scroll(self, amount: int) -> None:
        raise self._browser_only()

    async def screenshot(self) -> bytes:
        raise self._browser_only()
