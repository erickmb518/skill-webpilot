# -*- coding: utf-8 -*-
"""
webpilot_core/engines/base.py - What an engine offers to the runner.

Two engines implement it: ``HttpEngine`` (static pages, no JavaScript) and ``BrowserEngine`` (remote browser).
Extraction always goes through ``soup()`` and ``webpilot_core.extract``.
"""
from dataclasses import dataclass
from typing import List, Optional, Protocol

from bs4 import BeautifulSoup

DEFAULT_VIEWPORTS = {"desktop": (1366, 900), "mobile": (390, 844)}


@dataclass
class FileOut:
    """A file produced by a step (download or screenshot)."""

    filename: str
    data: bytes
    mime_type: str


class Engine(Protocol):
    """Operations a routine step can ask for."""

    url: str
    pages_visited: int
    notes: List[str]

    async def open(self) -> None: ...

    async def close(self) -> None: ...

    async def goto(self, url: str, timeout_ms: int) -> None: ...

    async def soup(self) -> BeautifulSoup: ...

    async def follow(self, selector: str, timeout_ms: int, watch: str = "") -> bool: ...

    async def download(self, selector: str, timeout_ms: int) -> FileOut: ...

    async def click(self, selector: str, timeout_ms: int) -> None: ...

    async def fill(self, selector: str, value: str, timeout_ms: int) -> None: ...

    async def select(self, selector: str, value: str, timeout_ms: int) -> None: ...

    async def press(self, key: str, selector: Optional[str], timeout_ms: int) -> None: ...

    async def wait_for(self, selector: str, state: str, timeout_ms: int) -> None: ...

    async def scroll(self, amount: int) -> None: ...

    async def screenshot(self) -> bytes: ...

    async def element_image(self, selector: str, timeout_ms: int) -> bytes: ...
