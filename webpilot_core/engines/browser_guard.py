# -*- coding: utf-8 -*-
"""
webpilot_core/engines/browser_guard.py - Public-address guard for every request and WebSocket of a browser page.

Playwright calls a route handler only for the first URL of a redirect chain, so a public page answering with a
redirect to an internal address would be followed unchecked. The guard therefore fetches each allowed request itself
without following redirects (``route.fetch(max_redirects=0)``), checks the ``Location`` of a redirect and only then
hands the response to the page; the browser's next hop is a new request that comes back through the guard.
WebSockets get the same check (``route_web_socket``). Images, media and fonts are not loaded unless the routine asks
(faster pages, less traffic); a screenshot step turns them on.

With the company proxy the final name lookup and connection are the proxy's, so after the first-URL check the
request goes on with ``route.continue_()``: the browser keeps its own pooled connections (one new connection per
resource through a distant proxy costs about a second each). Redirects then go through the proxy too, loopback
included (``bypass="<-loopback>"`` in ``Proxy.for_browser``), and the proxy must refuse internal destinations.

The address check runs where the plugin is; the browser resolves names again on its own side. A network rule on the
browser server that forbids internal destinations is still required to close DNS rebinding (asked to the operator).
"""
from typing import Any, Dict
from urllib.parse import urljoin, urlsplit

from webpilot_core.errors import PilotError
from webpilot_core.safe_http import resolve_public_async

PASS_SCHEMES = ("data:", "blob:", "about:")
HEAVY_TYPES = ("image", "media", "font")
FETCH_TIMEOUT_MS = 30_000


def _as_http(url: str) -> str:
    if url.startswith("wss://"):
        return "https://" + url[6:]
    if url.startswith("ws://"):
        return "http://" + url[5:]
    return url


class BrowserGuard:
    """Decides, per run, which requests of the page may leave and counts what was cut."""

    def __init__(self, load_media: bool, via_proxy: bool = False) -> None:
        self.load_media = load_media
        self.via_proxy = via_proxy
        self.blocked = 0
        self.skipped_media = 0
        self.failure = ""  # last network failure of a fetch (a proxy that is down shows here)
        self._hosts: Dict[str, bool] = {}

    async def allowed(self, url: str) -> bool:
        """True for ``data:``/``blob:``/``about:`` and for http(s)/ws(s) addresses that resolve only to public IPs."""
        if url.startswith(PASS_SCHEMES):
            return True
        target = _as_http(url)
        parts = urlsplit(target)
        if parts.scheme not in ("http", "https"):
            return False
        key = f"{parts.scheme}://{parts.netloc.lower()}"
        if key not in self._hosts:
            try:
                await resolve_public_async(target)
                self._hosts[key] = True
            except PilotError:
                self._hosts[key] = False
        return self._hosts[key]

    async def on_request(self, route: Any) -> None:
        """
        Route handler of the browser context.

        @pattern Guard / Interceptor
        @governedBy .agents/ARCHITECT.md#seguranca
        @preExecution Installed with ``context.route("**/*", guard.on_request)``.
        @postExecution The request is continued, fulfilled after the redirect check, or aborted.
        """
        request = route.request
        url = request.url
        if url.startswith(PASS_SCHEMES):
            await route.continue_()
            return
        if not self.load_media and request.resource_type in HEAVY_TYPES:
            self.skipped_media += 1
            await route.abort("blockedbyclient")
            return
        if not await self.allowed(url):
            self.blocked += 1
            await route.abort("blockedbyclient")
            return
        if self.via_proxy:  # the proxy connects and refuses internal hops; the browser reuses its connections
            await route.continue_()
            return
        try:
            response = await route.fetch(max_redirects=0, timeout=FETCH_TIMEOUT_MS)
        except Exception as exc:  # noqa: BLE001 - network failure of this resource: the page sees a failed request
            self.failure = str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__
            await route.abort("failed")
            return
        location = response.headers.get("location", "")
        if 300 <= response.status < 400 and location and not await self.allowed(urljoin(url, location)):
            self.blocked += 1
            await route.abort("blockedbyclient")
            return
        await route.fulfill(response=response)

    async def on_websocket(self, ws: Any) -> None:
        """WebSocket handler: connect to the real server only when its address is public."""
        if await self.allowed(ws.url):
            ws.connect_to_server()
        else:
            self.blocked += 1
            await ws.close(code=1008, reason="blocked")
