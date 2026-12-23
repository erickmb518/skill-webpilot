# -*- coding: utf-8 -*-
"""
webpilot_core/http_session.py - HTTP session of one run: kept connections and cookies, every hop guarded.

The light engine reads several pages of the same site (pagination, links). A session keeps one client per site, so
connections are reused, and a cookie jar keyed by the real host name (the connection goes to the checked IP, so the
standard library jar does the domain, path, expiry and ``Secure`` rules against the original URL). Clients are per
site because the pinned connection pool is keyed by IP: two sites on the same IP must not share a TLS connection.
"""
import urllib.request
from email.message import Message
from http.cookiejar import CookieJar
from typing import Any, Dict, Optional
from urllib.parse import urljoin, urlsplit

import httpx

from webpilot_core.errors import PilotError
from webpilot_core.proxy import Proxy, proxy_failure
from webpilot_core.safe_http import (
    CHUNK,
    USER_AGENT,
    Download,
    decode_data_url,
    filename_from,
    parse_type,
    pinned_request,
    resolve_public_async,
    too_big,
)

MAX_CLIENTS = 20


class _ResponseInfo:
    """Minimal response object for ``CookieJar.extract_cookies`` (it reads ``info().get_all('Set-Cookie')``)."""

    def __init__(self, response: httpx.Response) -> None:
        self._msg = Message()
        for key, value in response.headers.multi_items():
            self._msg[key] = value

    def info(self) -> Message:
        return self._msg


class SafeSession:
    """Guarded GETs that share connections and cookies, closed at the end of the run."""

    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None, proxy: Optional[Proxy] = None) -> None:
        self._transport = transport
        self._proxy = proxy
        self._clients: Dict[str, httpx.AsyncClient] = {}
        self.cookies = CookieJar()

    def _client(self, origin: str, timeout: float) -> httpx.AsyncClient:
        client = self._clients.get(origin)
        if client is None:
            if len(self._clients) >= MAX_CLIENTS:
                raise PilotError("TOO_MANY_SITES", "A rotina abriu sites demais numa execução.",
                                 f"O limite é de {MAX_CLIENTS} sites diferentes por execução.",
                                 "Divida a coleta em rotinas menores, uma por site.")
            kwargs: Dict[str, Any] = {"transport": self._transport} if self._transport is not None else {}
            if self._proxy is not None and self._transport is None:
                kwargs["proxy"] = self._proxy.for_http()
            client = httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False, **kwargs)
            self._clients[origin] = client
        client.timeout = httpx.Timeout(timeout)
        return client

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()

    def _cookie_header(self, url: str) -> str:
        request = urllib.request.Request(url)
        self.cookies.add_cookie_header(request)
        return request.get_header("Cookie") or ""

    async def get(self, url: str, *, max_bytes: int, truncate: bool, timeout: float = 15.0,
                  max_redirects: int = 5) -> Download:
        """
        GET a public URL following redirects, pinning the checked IP on every hop and capping the body.

        @pattern Guard / Adapter
        @governedBy .agents/ARCHITECT.md#seguranca
        @preExecution ``max_bytes`` > 0; ``truncate`` says whether an oversized body is cut (pages) or refused (files).
        @postExecution ``Download``; cookies of every hop stored; ``PilotError`` for private targets, too many
        redirects, HTTP errors or oversize.
        """
        if url.strip().lower().startswith("data:"):
            return decode_data_url(url.strip())
        current = url
        base = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.6"}
        for _ in range(max_redirects + 1):
            target = await resolve_public_async(current)
            headers = dict(base)
            cookie = self._cookie_header(target.url)
            if cookie:
                headers["Cookie"] = cookie
            if self._proxy is None:
                pinned_url, req_headers, extensions = pinned_request(target, headers)
            else:  # through a tunnel the TLS name is the URL host: ask by name (checked public above)
                pinned_url, req_headers, extensions = target.url, headers, {}
            parts = urlsplit(target.url)
            client = self._client(f"{parts.scheme}://{target.host}:{target.port}", timeout)
            try:
                async with client.stream("GET", pinned_url, headers=req_headers, extensions=extensions) as resp:
                    self.cookies.extract_cookies(_ResponseInfo(resp), urllib.request.Request(target.url))
                    if resp.is_redirect and resp.headers.get("location"):
                        current = urljoin(target.url, resp.headers["location"])
                        continue
                    if resp.status_code == 407 and self._proxy is not None:
                        raise proxy_failure(self._proxy, "usuário ou senha recusados, erro 407")
                    if resp.status_code >= 400:
                        raise PilotError("SITE_UNREACHABLE", f"O endereço '{target.url[:200]}' respondeu com erro "
                                         f"{resp.status_code}.", "O site recusou o pedido ou a página não existe.",
                                         "Confira o endereço no navegador; páginas que pedem login precisam do "
                                         "motor Navegador.")
                    declared = resp.headers.get("content-length", "")
                    if not truncate and declared.isdigit() and int(declared) > max_bytes:
                        raise too_big(target.url, int(declared), max_bytes)
                    body, cut = bytearray(), False
                    async for chunk in resp.aiter_bytes(CHUNK):
                        body.extend(chunk)
                        if len(body) > max_bytes:
                            if not truncate:
                                raise too_big(target.url, len(body), max_bytes)
                            del body[max_bytes:]
                            cut = True
                            break
                    ctype, charset = parse_type(resp.headers.get("content-type", ""))
                    name = filename_from(target.url, resp.headers.get("content-disposition", ""))
                    return Download(bytes(body), ctype, charset, target.url, resp.status_code, name, cut)
            except httpx.ProxyError as exc:
                raise proxy_failure(self._proxy, type(exc).__name__) from None
            except httpx.HTTPError as exc:
                if self._proxy is not None and isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
                    raise proxy_failure(self._proxy, type(exc).__name__) from None
                raise PilotError("SITE_UNREACHABLE", f"Não foi possível conectar em '{target.url[:200]}'.",
                                 f"Falha de rede: {type(exc).__name__}.",
                                 "Confira se o site está no ar e tente de novo; se persistir, aumente o tempo "
                                 "limite nas opções da rotina.") from None
        raise PilotError("SITE_UNREACHABLE", f"Redirecionamentos demais ao abrir '{url[:200]}'.",
                         f"O site redirecionou mais de {max_redirects} vezes.", "Use o endereço final da página.")


async def safe_get(url: str, *, max_bytes: int, truncate: bool, timeout: float = 15.0, max_redirects: int = 5,
                   transport: Optional[httpx.AsyncBaseTransport] = None, proxy: Optional[Proxy] = None) -> Download:
    """One guarded GET with a session of its own (tools and single requests)."""
    session = SafeSession(transport, proxy)
    try:
        return await session.get(url, max_bytes=max_bytes, truncate=truncate, timeout=timeout,
                                 max_redirects=max_redirects)
    finally:
        await session.aclose()
