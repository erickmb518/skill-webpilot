# -*- coding: utf-8 -*-
"""
webpilot_core/safe_http.py - Public-only HTTP GET with pinned IP and a hard size cap (SSRF guard), plus ``data:`` URLs.

The plugin shares the network of the nexStudio pod, so an address typed in a routine could reach internal services.
Every hop (first request and each redirect) resolves the host once, refuses private, loopback, link-local, reserved
or multicast addresses and internal names, and then connects to that exact checked IP: the URL host is replaced by
the IP while the ``Host`` header and the TLS SNI/certificate check keep the original name, so a DNS answer that
changes between the check and the connection (DNS rebinding) cannot reach an internal address.

The HTTP session that uses this guard is ``http_session.SafeSession``. ``data:`` URLs (text only, up to ``MAX_DATA_URL_BYTES``) are decoded without network: they make test pages and the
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
from urllib.parse import unquote_to_bytes, urlsplit, urlunsplit

from webpilot_core.errors import PilotError

_INTERNAL_SUFFIXES = (".local", ".internal", ".svc", ".cluster.local", ".lan", ".localhost", ".home.arpa")
CHUNK = 64 * 1024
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


def parse_type(header: str) -> Tuple[str, str]:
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
    ctype, charset = parse_type(media or "text/plain;charset=US-ASCII")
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


def pinned_request(target: PublicTarget, headers: Dict[str, str]) -> Tuple[str, Dict[str, str], Dict[str, str]]:
    parts = urlsplit(target.url)
    ip_host = f"[{target.ip}]" if ":" in target.ip else target.ip
    pinned_url = urlunsplit((parts.scheme, f"{ip_host}:{target.port}", parts.path or "/", parts.query, ""))
    default_port = 443 if parts.scheme == "https" else 80
    host_header = target.host if target.port == default_port else f"{target.host}:{target.port}"
    extensions = {"sni_hostname": target.host} if parts.scheme == "https" else {}
    return pinned_url, {**headers, "Host": host_header}, extensions


def filename_from(url: str, disposition: str) -> str:
    if disposition:
        msg = Message()
        msg["content-disposition"] = disposition
        name = msg.get_filename()
        if name:
            return name.replace("/", "_").replace("\\", "_")[:150]
    tail = urlsplit(url).path.rsplit("/", 1)[-1]
    return (tail or "arquivo").replace("\\", "_")[:150]


def too_big(url: str, size: int, limit: int) -> PilotError:
    return PilotError("CONTENT_TOO_LARGE", f"O conteúdo de '{url[:200]}' passa do limite de "
                      f"{limit // (1024 * 1024)} MB.", f"Recebidos pelo menos {size} bytes.",
                      "Baixe um arquivo menor ou divida a coleta em páginas menores.")
