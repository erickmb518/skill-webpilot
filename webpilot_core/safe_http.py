# -*- coding: utf-8 -*-
"""
webpilot_core/safe_http.py - Public-only HTTP GET with pinned IP and a hard size cap (SSRF guard), plus ``data:`` URLs.

The plugin shares the network of the nexStudio pod, so an address typed in a routine could reach internal services.
Every hop (first request and each redirect) resolves the host once, refuses private, loopback, link-local, reserved
or multicast addresses and internal names, and then connects to that exact checked IP: the URL host is replaced by
the IP while the ``Host`` header and the TLS SNI/certificate check keep the original name, so a DNS answer that
changes between the check and the connection (DNS rebinding) cannot reach an internal address.

``data:`` URLs (text only, up to ``MAX_DATA_URL_BYTES``) are decoded without network: they make test pages and the
acceptance scenarios deterministic.
"""
import asyncio
import base64
import binascii
import ipaddress
import socket
from dataclasses import dataclass
from email.message import Message
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import unquote_to_bytes, urljoin, urlsplit, urlunsplit

import httpx

from webpilot_core.errors import PilotError

_INTERNAL_SUFFIXES = (".local", ".internal", ".svc", ".cluster.local", ".lan", ".localhost", ".home.arpa")
_CHUNK = 64 * 1024
MAX_DATA_URL_BYTES = 512 * 1024
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

Resolver = Callable[[str, int], List[str]]


def _system_resolver(host: str, port: int) -> List[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


_resolver: Resolver = _system_resolver


def set_resolver(resolver: Optional[Resolver]) -> None:
    """Replace the DNS resolver (tests only); ``None`` restores the system resolver."""
    global _resolver
    _resolver = resolver or _system_resolver


@dataclass(frozen=True)
class PublicTarget:
    """A URL already checked as public, with the IP the connection must use."""

    url: str
    host: str
    port: int
    ip: str


def _not_allowed(address: str, why: str) -> PilotError:
    return PilotError(
        "URL_NOT_ALLOWED",
        f"O endereço '{address[:200]}' não pode ser acessado.",
        why,
        "Use um endereço público da internet (https://...). Endereços internos, de rede privada ou da própria "
        "máquina são bloqueados por segurança.",
    )


def normalize_url(url: str) -> Tuple[str, str, int]:
    """Normalize ``url`` (https by default) and refuse non-http(s) schemes and internal names without DNS."""
    raw = (url or "").strip()
    if raw and "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise _not_allowed(url, "Só valem endereços http ou https com um domínio.")
    if parts.username or parts.password:
        raise _not_allowed(url, "O endereço traz usuário ou senha embutidos.")
    host = parts.hostname.lower().rstrip(".")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is None and ("." not in host or host.endswith(_INTERNAL_SUFFIXES)):
        raise _not_allowed(url, f"'{host}' é um nome interno.")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return raw, host, port


def _is_blocked(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%")[0])
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
            or ip.is_unspecified or not ip.is_global)


def resolve_public(url: str) -> PublicTarget:
    """
    Resolve the URL host once and return the target only if every address is public.

    @pattern Guard
    @governedBy .agents/ARCHITECT.md#seguranca
    @preExecution Raw URL from a routine, a tool argument or a redirect.
    @postExecution ``PublicTarget`` with the checked IP, or ``PilotError`` (``URL_NOT_ALLOWED``/``SITE_UNREACHABLE``).
    """
    raw, host, port = normalize_url(url)
    try:
        addrs = _resolver(host, port)
    except (socket.gaierror, UnicodeError, OSError):
        addrs = []
    if not addrs:
        raise PilotError("SITE_UNREACHABLE", f"O domínio '{host}' não foi encontrado.",
                         "O nome não respondeu na consulta de endereço (DNS).",
                         "Confira se o endereço está escrito certo e se o site está no ar.")
    if any(_is_blocked(a) for a in addrs):
        raise _not_allowed(url, f"'{host}' aponta para um endereço privado ou reservado.")
    return PublicTarget(url=raw, host=host, port=port, ip=addrs[0].split("%")[0])


async def resolve_public_async(url: str) -> PublicTarget:
    """``resolve_public`` without blocking the event loop."""
    return await asyncio.to_thread(resolve_public, url)


@dataclass
class Download:
    """Body (at most ``max_bytes``), media type, final URL, HTTP status, suggested file name and whether it was cut."""

    content: bytes
    content_type: str
    charset: str
    final_url: str
    status: int
    filename: str
    truncated: bool

    def text(self) -> str:
        """Body decoded with the declared charset (UTF-8 when absent or unknown)."""
        try:
            return self.content.decode(self.charset or "utf-8", errors="replace")
        except LookupError:
            return self.content.decode("utf-8", errors="replace")


def _parse_type(header: str) -> Tuple[str, str]:
    msg = Message()
    msg["content-type"] = header or "application/octet-stream"
    return msg.get_content_type().lower(), (msg.get_param("charset") or "")  # type: ignore[return-value]


def decode_data_url(url: str) -> Download:
    """Decode a ``data:`` URL (text media types only) without network."""
    head, sep, payload = url[5:].partition(",")
    if not sep:
        raise _not_allowed(url[:60], "O endereço data: não tem a vírgula que separa o conteúdo.")
    is_b64 = head.endswith(";base64")
    media = head[:-7] if is_b64 else head
    ctype, charset = _parse_type(media or "text/plain;charset=US-ASCII")
    if not ctype.startswith("text/") and ctype not in ("application/xhtml+xml", "application/json"):
        raise _not_allowed(url[:60], "Endereço data: só vale para páginas de texto (text/html).")
    try:
        body = base64.b64decode(payload, validate=True) if is_b64 else unquote_to_bytes(payload)
    except (binascii.Error, ValueError):
        raise _not_allowed(url[:60], "O conteúdo base64 do endereço data: é inválido.") from None
    if len(body) > MAX_DATA_URL_BYTES:
        raise PilotError("CONTENT_TOO_LARGE", "A página de teste (data:) passa do limite.",
                         f"Ela tem {len(body)} bytes; o máximo é {MAX_DATA_URL_BYTES}.",
                         "Use uma página de teste menor ou um endereço público.")
    return Download(body, ctype, charset or "utf-8", "about:blank", 200, "pagina.html", False)


def _pinned_request(target: PublicTarget, headers: Dict[str, str]) -> Tuple[str, Dict[str, str], Dict[str, str]]:
    parts = urlsplit(target.url)
    ip_host = f"[{target.ip}]" if ":" in target.ip else target.ip
    pinned_url = urlunsplit((parts.scheme, f"{ip_host}:{target.port}", parts.path or "/", parts.query, ""))
    default_port = 443 if parts.scheme == "https" else 80
    host_header = target.host if target.port == default_port else f"{target.host}:{target.port}"
    extensions = {"sni_hostname": target.host} if parts.scheme == "https" else {}
    return pinned_url, {**headers, "Host": host_header}, extensions


def _filename(url: str, disposition: str) -> str:
    if disposition:
        msg = Message()
        msg["content-disposition"] = disposition
        name = msg.get_filename()
        if name:
            return name.replace("/", "_").replace("\\", "_")[:150]
    tail = urlsplit(url).path.rsplit("/", 1)[-1]
    return (tail or "arquivo").replace("\\", "_")[:150]


async def safe_get(url: str, *, max_bytes: int, truncate: bool, timeout: float = 15.0, max_redirects: int = 5,
                   transport: Optional[httpx.AsyncBaseTransport] = None) -> Download:
    """
    GET a public URL following redirects, pinning the checked IP on every hop and capping the body.

    @pattern Guard / Adapter
    @governedBy .agents/ARCHITECT.md#seguranca
    @preExecution ``max_bytes`` > 0; ``truncate`` says whether an oversized body is cut (pages) or refused (files).
    @postExecution ``Download``; ``PilotError`` for private targets, too many redirects, HTTP errors or oversize.
    """
    if url.strip().lower().startswith("data:"):
        return decode_data_url(url.strip())
    current = url
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
               "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.6"}
    kwargs = {"transport": transport} if transport is not None else {}
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, verify=True, **kwargs) as client:
        for _ in range(max_redirects + 1):
            target = await resolve_public_async(current)
            pinned_url, req_headers, extensions = _pinned_request(target, headers)
            try:
                async with client.stream("GET", pinned_url, headers=req_headers, extensions=extensions) as resp:
                    if resp.is_redirect and resp.headers.get("location"):
                        current = urljoin(target.url, resp.headers["location"])
                        continue
                    if resp.status_code >= 400:
                        raise PilotError("SITE_UNREACHABLE", f"O endereço '{target.url[:200]}' respondeu com erro "
                                         f"{resp.status_code}.", "O site recusou o pedido ou a página não existe.",
                                         "Confira o endereço no navegador; páginas que pedem login precisam do "
                                         "motor Navegador.")
                    declared = resp.headers.get("content-length", "")
                    if not truncate and declared.isdigit() and int(declared) > max_bytes:
                        raise _too_big(target.url, int(declared), max_bytes)
                    body, cut = bytearray(), False
                    async for chunk in resp.aiter_bytes(_CHUNK):
                        body.extend(chunk)
                        if len(body) > max_bytes:
                            if not truncate:
                                raise _too_big(target.url, len(body), max_bytes)
                            del body[max_bytes:]
                            cut = True
                            break
                    ctype, charset = _parse_type(resp.headers.get("content-type", ""))
                    name = _filename(target.url, resp.headers.get("content-disposition", ""))
                    return Download(bytes(body), ctype, charset, target.url, resp.status_code, name, cut)
            except httpx.HTTPError as exc:
                raise PilotError("SITE_UNREACHABLE", f"Não foi possível conectar em '{target.url[:200]}'.",
                                 f"Falha de rede: {type(exc).__name__}.",
                                 "Confira se o site está no ar e tente de novo; se persistir, aumente o tempo "
                                 "limite nas opções da rotina.") from None
    raise PilotError("SITE_UNREACHABLE", f"Redirecionamentos demais ao abrir '{url[:200]}'.",
                     f"O site redirecionou mais de {max_redirects} vezes.", "Use o endereço final da página.")


def _too_big(url: str, size: int, limit: int) -> PilotError:
    return PilotError("CONTENT_TOO_LARGE", f"O conteúdo de '{url[:200]}' passa do limite de "
                      f"{limit // (1024 * 1024)} MB.", f"Recebidos pelo menos {size} bytes.",
                      "Baixe um arquivo menor ou divida a coleta em páginas menores.")
