# -*- coding: utf-8 -*-
"""
webpilot_core/engines/browser_shared.py - One connection to the browser server per plugin process.

Starting the Playwright driver and connecting costs about half a second and a process per run; the connection is
kept and reused, and each run gets only its own browser context (cookies, storage and pages isolated per run, closed
at the end). Playwright objects belong to one event loop: a new loop (tests, a restart) gets a new connection.
"""
import asyncio
from dataclasses import dataclass
from typing import Any, Dict, Optional

CONNECT_TIMEOUT_MS = 20_000


@dataclass
class _Connection:
    loop: asyncio.AbstractEventLoop
    address: str
    playwright: Any
    browser: Any


_current: Optional[_Connection] = None
_locks: Dict[int, asyncio.Lock] = {}


def _lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _locks.get(id(loop))
    if lock is None:
        _locks.clear()
        lock = _locks[id(loop)] = asyncio.Lock()
    return lock


def _alive(conn: Optional[_Connection], address: str) -> bool:
    if conn is None or conn.loop is not asyncio.get_running_loop() or conn.address != address:
        return False
    try:
        return bool(conn.browser.is_connected())
    except Exception:  # noqa: BLE001 - a broken object means a new connection
        return False


async def browser_for(address: str) -> Any:
    """
    The connected browser for ``address``, connecting once per process and event loop.

    @pattern Singleton / Object Pool
    @governedBy docs/overview.md
    @preExecution ``address`` is a ``ws://``/``wss://`` endpoint of a browser server.
    @postExecution A connected ``Browser``; connection errors propagate to the caller.
    """
    global _current
    if _alive(_current, address):
        return _current.browser
    async with _lock():
        if _alive(_current, address):
            return _current.browser
        old = _current
        _current = None
        if old is not None and old.loop is asyncio.get_running_loop():
            await _shutdown(old)
        from playwright.async_api import async_playwright

        playwright = await async_playwright().start()
        try:
            browser = await playwright.chromium.connect(address, timeout=CONNECT_TIMEOUT_MS)
        except Exception:
            await playwright.stop()
            raise
        _current = _Connection(asyncio.get_running_loop(), address, playwright, browser)
        return browser


async def _shutdown(conn: _Connection) -> None:
    for closer in (conn.browser.close, conn.playwright.stop):
        try:
            await closer()
        except Exception:  # noqa: BLE001 - best effort
            pass


async def reset() -> None:
    """Drop the shared connection (after a connection error, so the next run reconnects)."""
    global _current
    conn, _current = _current, None
    if conn is not None and conn.loop is asyncio.get_running_loop():
        await _shutdown(conn)
