# -*- coding: utf-8 -*-
"""
tests/fakes.py - Test doubles: a ``Run`` without nexStudio, a scripted browser engine and HTML pages.
"""
import asyncio
import base64
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from nexstudio_skill import Cancelled

from webpilot_core.engines.base import FileOut
from webpilot_core.errors import selector_not_found
from webpilot_core.extract import parse


def data_url(html: str) -> str:
    return "data:text/html;base64," + base64.b64encode(html.encode("utf-8")).decode()


PRODUCTS = ("<html><head><title>Loja</title></head><body><h1>Produtos</h1>"
            "<div class='produto'><h2 class='nome'>Caneta</h2><span class='preco'>2,50</span><a href='/caneta'>ver</a></div>"
            "<div class='produto'><h2 class='nome'>Caderno</h2><span class='preco'>18,90</span><a href='/caderno'>ver</a></div>"
            "<div class='produto'><h2 class='nome'>Lápis</h2><span class='preco'>1,20</span></div>"
            "</body></html>")


class FakeCall:
    def __init__(self, secrets: Optional[Dict[str, str]] = None) -> None:
        self.secrets = secrets or {}
        self.model_url, self.model_token = "", ""  # nexStudio's AI of the run (contract 1.5)

    def secret(self, name: str) -> str:
        return self.secrets.get(name, "")


class FakeRun:
    """Same methods the runner uses on ``nexstudio_skill.Run``, recording events and files."""

    def __init__(self, artifact: Dict[str, Any], input: Optional[Dict[str, Any]] = None,
                 secrets: Optional[Dict[str, str]] = None) -> None:
        self.artifact = artifact
        self.input = input or {}
        self.call = FakeCall(secrets)
        self.events: List[tuple] = []
        self.files: Dict[str, bytes] = {}
        self.cancel = False

    @asynccontextmanager
    async def step(self, name: str, message: str = ""):
        self.events.append(("step_started", name, message))
        yield
        self.events.append(("step_finished", name, message))

    async def log(self, message: str, *, level: str = "info", data: Any = None) -> None:
        self.events.append(("message", level, message))

    async def sleep(self, seconds: float) -> None:
        if self.cancel:
            raise Cancelled()
        await asyncio.sleep(0)

    def check_cancelled(self) -> None:
        if self.cancel:
            raise Cancelled()

    async def save_file(self, filename: str, data: bytes, mime_type: str = "") -> Dict[str, Any]:
        self.files[filename] = data
        return {"id": filename}


class ScriptedBrowser:
    """A browser engine double: pages by URL, records every interaction (values included, to check masking)."""

    def __init__(self, pages: Dict[str, str]) -> None:
        self.pages = pages
        self.url = ""
        self.pages_visited = 0
        self.actions: List[tuple] = []
        self.closed = False
        self.notes = []
        self.guard = object()  # marks a browser engine for the error screenshot

    async def open(self) -> None:
        self.actions.append(("open",))

    async def close(self) -> None:
        self.closed = True

    async def goto(self, url: str, timeout_ms: int) -> None:
        self.url, self.pages_visited = url, self.pages_visited + 1

    async def soup(self):
        return parse(self.pages.get(self.url, "<html></html>"))

    async def follow(self, selector: str, timeout_ms: int, watch: str = "") -> bool:
        return False

    async def download(self, selector: str, timeout_ms: int) -> FileOut:
        return FileOut("extrato.pdf", b"%PDF-1.4", "application/pdf")

    async def click(self, selector: str, timeout_ms: int) -> None:
        if selector == "#quebrado":
            raise selector_not_found(selector)
        self.actions.append(("click", selector))

    async def fill(self, selector: str, value: str, timeout_ms: int) -> None:
        self.actions.append(("fill", selector, value))

    async def select(self, selector: str, value: str, timeout_ms: int) -> None:
        self.actions.append(("select", selector, value))

    async def press(self, key: str, selector: Optional[str], timeout_ms: int) -> None:
        self.actions.append(("press", key, selector))

    async def wait_for(self, selector: str, state: str, timeout_ms: int) -> None:
        self.actions.append(("wait_for", selector, state))

    async def scroll(self, amount: int) -> None:
        self.actions.append(("scroll", amount))

    async def screenshot(self) -> bytes:
        return b"\x89PNG fake"

    async def element_image(self, selector: str, timeout_ms: int) -> bytes:
        self.actions.append(("element_image", selector))
        return b"\x89PNG captcha"
