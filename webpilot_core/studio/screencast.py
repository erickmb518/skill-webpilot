# -*- coding: utf-8 -*-
"""
webpilot_core/studio/screencast.py - Live screen of a studio page, pushed as frames instead of polled.

The browser sends a JPEG each time the page repaints (``Page.startScreencast``), so an idle page costs nothing and a
scrolling page sends every change. The panel reads them from one long HTTP response (``stream``): each frame is a
4-byte big-endian length followed by the JPEG. When the browser server does not offer the screencast, frames come from
screenshots taken in a loop, sent only when the image changed.
"""
import asyncio
import base64
import hashlib
import time
from typing import Any, AsyncIterator, Optional, Tuple

QUALITY = 55
STREAM_SECONDS = 50
FALLBACK_INTERVAL = 0.12


class Screencast:
    """Latest frame of one page, with waiters notified on every new frame."""

    def __init__(self, context: Any, page: Any, width: int, height: int) -> None:
        self._context, self._page = context, page
        self._size = (width, height)
        self._cdp: Any = None
        self._tasks: set = set()
        self._new = asyncio.Event()  # replaced on every frame: waiters never hold a lock (a cut connection can't jam it)
        self.frame = b""
        self.seq = 0
        self.native = False
        self.failed = False

    async def start(self) -> None:
        """Start the browser screencast once; on failure the stream falls back to screenshots."""
        if self._cdp is not None or self.failed:
            return
        try:
            self._cdp = await self._context.new_cdp_session(self._page)
            self._cdp.on("Page.screencastFrame", self._schedule)
            await self._cdp.send("Page.startScreencast", {"format": "jpeg", "quality": QUALITY,
                                                          "maxWidth": self._size[0], "maxHeight": self._size[1]})
            self.native = True
        except Exception:  # noqa: BLE001 - not offered by this browser server: use screenshots
            self._cdp, self.failed = None, True

    def _schedule(self, params: dict) -> None:
        task = asyncio.ensure_future(self._on_frame(params))
        self._tasks.add(task)  # a task nobody references can be dropped before it acks; the browser then stops sending
        task.add_done_callback(self._tasks.discard)

    async def _on_frame(self, params: dict) -> None:
        try:
            await self._cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
        except Exception:  # noqa: BLE001 - page closing
            pass
        self.publish(base64.b64decode(params.get("data") or ""))

    def publish(self, data: bytes) -> None:
        if not data:
            return
        self.frame, self.seq = data, self.seq + 1
        done, self._new = self._new, asyncio.Event()
        done.set()

    async def wait_after(self, seq: int, timeout: float) -> Tuple[int, bytes]:
        """The first frame newer than ``seq`` (or the current one when the wait times out)."""
        if self.seq <= seq:
            try:
                await asyncio.wait_for(self._new.wait(), timeout)
            except asyncio.TimeoutError:
                pass
        return self.seq, self.frame

    async def snapshot(self) -> Optional[bytes]:
        try:
            return await self._page.screenshot(type="jpeg", quality=QUALITY, scale="css", timeout=5000)
        except Exception:  # noqa: BLE001 - navigation in progress
            return None

    async def stop(self) -> None:
        if self._cdp is not None:
            try:
                await self._cdp.send("Page.stopScreencast")
                await self._cdp.detach()
            except Exception:  # noqa: BLE001 - already gone with the context
                pass
            self._cdp = None


async def stream(cast: Screencast, alive: Any, current: Any = lambda: True,
                 seconds: float = STREAM_SECONDS) -> AsyncIterator[bytes]:
    """
    Frames for one panel connection, for ``seconds`` (the panel reconnects); ``alive()`` keeps the session in use and
    the stream ends as soon as ``current()`` is false (studio closed or reopened: the panel must follow the new one).

    @pattern Push / Long Response
    @governedBy AGENTS.md#execução
    @preExecution Open studio session.
    @postExecution Length-prefixed JPEG chunks; the current frame first.
    """
    await cast.start()
    if not cast.frame:
        first = await cast.snapshot()
        if first:
            cast.publish(first)
    deadline = time.monotonic() + seconds
    sent, last_hash = -1, b""
    while time.monotonic() < deadline and current():
        if cast.failed:
            data = await cast.snapshot()
            digest = hashlib.md5(data or b"").digest()
            if data and digest != last_hash:
                last_hash = digest
                yield len(data).to_bytes(4, "big") + data
            alive()
            await asyncio.sleep(FALLBACK_INTERVAL)
            continue
        seq, data = await cast.wait_after(sent, timeout=1)
        alive()
        if seq != sent and data:
            sent = seq
            yield len(data).to_bytes(4, "big") + data
