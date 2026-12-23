# -*- coding: utf-8 -*-
"""
webpilot_core/studio/screencast.py - Live screen of a studio page, pushed as frames instead of polled.

The browser makes a JPEG each time the page repaints (``Page.startScreencast``), so an idle page costs nothing. The
panel asks for "the newest frame after N" (``next_frame``), one request at a time: on a slow link frames are skipped,
never queued, so the screen is never behind what the page shows. Frames are sent at most ``SEND_WIDTH`` wide (the
panel maps clicks by the page size, not the image size). When the browser server does not offer the screencast, each
request takes a screenshot instead.
"""
import asyncio
import base64
from typing import Any, Callable, Optional, Tuple

QUALITY = 40
SEND_WIDTH = 960
WAIT_SECONDS = 15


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
                                                          "maxWidth": min(self._size[0], SEND_WIDTH),
                                                          "maxHeight": self._size[1]})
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

    @property
    def size(self) -> Tuple[int, int]:
        return self._size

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


async def next_frame(cast: Screencast, after: int, alive: Callable[[], None], current: Callable[[], bool] = lambda: True,
                     wait: float = WAIT_SECONDS) -> Tuple[int, bytes]:
    """
    The newest frame with a number above ``after``, waiting up to ``wait`` seconds for the page to change.

    @pattern Long Poll (latest value)
    @governedBy AGENTS.md#execução
    @preExecution Open studio session.
    @postExecution (number, JPEG); the same number again when nothing changed (the panel just asks again).
    """
    await cast.start()
    alive()
    if cast.failed:
        data = await cast.snapshot()
        if data:
            cast.publish(data)
        return cast.seq, cast.frame
    if not cast.frame:
        first = await cast.snapshot()
        if first:
            cast.publish(first)
    waited = 0.0
    while cast.seq <= after and waited < wait and current():
        await cast.wait_after(after, timeout=1)
        waited += 1
    return cast.seq, cast.frame
