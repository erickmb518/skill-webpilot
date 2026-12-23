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
import json
from typing import Any, Callable, Dict, Optional, Tuple

QUALITY = 40
SEND_WIDTH = 960
MAP_WIDTH = 640
MAP_QUALITY = 35
MAP_MAX_HEIGHT = 12000
PAGE_INFO = "() => [Math.round(scrollY), Math.round(document.documentElement.scrollHeight), location.href]"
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
        self.frame_y = 0  # page scroll the frame shows, so the panel can place it and predict a scroll
        self.page_h = 0
        self.url = ""
        self.seq = 0
        self._mapping = False  # frames of the full-page capture are not the page the person sees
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
        if self._mapping:
            return
        y = (params.get("metadata") or {}).get("scrollOffsetY")
        self.publish(base64.b64decode(params.get("data") or ""), None if y is None else int(y))

    def publish(self, data: bytes, y: Optional[int] = None) -> None:
        if not data:
            return
        self.frame, self.seq = data, self.seq + 1
        if y is not None:
            self.frame_y = y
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

    async def page_info(self) -> Dict[str, Any]:
        """Scroll, page height and address now (the last known ones while the page is busy)."""
        try:
            y, h, url = await asyncio.wait_for(self._page.evaluate(PAGE_INFO), 0.5)
            self.page_h, self.url = int(h), str(url)
            return {"y": int(y), "h": self.page_h, "url": self.url}
        except Exception:  # noqa: BLE001 - navigating
            return {"y": self.frame_y, "h": self.page_h, "url": self.url}

    def header(self) -> bytes:
        """Frame description for the panel: 4-byte length + JSON."""
        meta = json.dumps({"y": self.frame_y, "h": self.page_h, "url": self.url,
                           "vw": self._size[0], "vh": self._size[1]}).encode()
        return len(meta).to_bytes(4, "big") + meta

    async def page_map(self) -> Tuple[Dict[str, Any], bytes]:
        """
        The whole page as one small JPEG, so the panel can draw the part a scroll reveals before its frame arrives.

        @pattern Prefetch
        @governedBy AGENTS.md#execução
        @preExecution Open studio session with a loaded page.
        @postExecution ({"h", "url", "w"}, JPEG at MAP_WIDTH wide, at most MAP_MAX_HEIGHT page pixels tall).
        """
        info = await self.page_info()
        width, height = self._size[0], max(1, min(info["h"] or self._size[1], MAP_MAX_HEIGHT))
        cdp = self._cdp or await self._context.new_cdp_session(self._page)
        self._mapping = True
        try:
            shot = await cdp.send("Page.captureScreenshot", {
                "format": "jpeg", "quality": MAP_QUALITY, "captureBeyondViewport": True, "fromSurface": True,
                "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": MAP_WIDTH / width}})
        finally:
            try:  # capturing beyond the viewport moves the scroll: put it back where the person left it
                await self._page.evaluate("(y) => window.scrollTo(0, y)", info["y"])
                await asyncio.sleep(0.15)
            finally:
                self._mapping = False
            if cdp is not self._cdp:
                await cdp.detach()
        return {"h": height, "url": info["url"], "w": width}, base64.b64decode(shot.get("data") or "")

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
        info = await cast.page_info()
        data = await cast.snapshot()
        if data:
            cast.publish(data, info["y"])
        return cast.seq, cast.frame
    if not cast.frame:
        first = await cast.snapshot()
        if first:
            cast.publish(first)
    waited = 0.0
    while cast.seq <= after and waited < wait and current():
        await cast.wait_after(after, timeout=1)
        waited += 1
    await cast.page_info()  # height and address with the frame
    return cast.seq, cast.frame
