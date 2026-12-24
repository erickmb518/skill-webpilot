# -*- coding: utf-8 -*-
"""
webpilot_core/proxy.py - Company proxy for the navigation: ``WEB_PROXY`` is the routine's ``options.proxy_url``.

Some sites accept only the company's network. With ``WEB_PROXY`` set (``http://proxy.company:3128``), both engines
leave through that proxy; without it nothing changes. The proxy user goes in the address (``http://joao@host:port``;
the last ``@`` splits it, so an ``@`` in the user works) and the password in ``WEB_PROXY_PASSWORD`` as typed, with no
URL encoding (nexStudio allows five personal keys per plugin, so there is no separate user key). The proxy itself must be a public address (the
guard that keeps routines away from internal addresses applies to it too), and its user and password never appear in
messages, logs or results. Destinations are still checked, but through a proxy the final name lookup is the proxy's:
the company proxy should refuse internal destinations on its side.

This is routing through a network the company controls, not a way around a site's protection: there is no rotation
and nothing hides that the browser is automated.
"""
import os
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, Optional
from urllib.parse import quote, unquote, urlsplit

from webpilot_core.errors import PilotError
from webpilot_core.safe_http import resolve_public_async

PROXY_SECRET = "WEB_PROXY"
PASSWORD_SECRET = "WEB_PROXY_PASSWORD"
SCHEMES = ("http", "https")


@dataclass(frozen=True)
class Proxy:
    """A parsed proxy; ``label`` is safe to show (no user or password)."""

    scheme: str
    host: str
    port: int
    username: str = ""
    password: str = ""

    @property
    def label(self) -> str:
        return f"{self.host}:{self.port}"

    @property
    def server(self) -> str:
        return f"{self.scheme}://{self.host}:{self.port}"

    def for_browser(self) -> Dict[str, str]:
        """Proxy setting of a browser context."""
        out = {"server": self.server, "bypass": "<-loopback>"}  # even localhost goes through the proxy
        if self.username:
            out.update(username=self.username, password=self.password)
        return out

    def for_http(self) -> str:
        """Proxy URL for the HTTP client, with the credentials quoted."""
        if not self.username:
            return self.server
        auth = f"{quote(self.username, safe='')}:{quote(self.password, safe='')}@"
        return f"{self.scheme}://{auth}{self.host}:{self.port}"


def _invalid(why: str) -> PilotError:
    return PilotError("INVALID_PROXY", "O proxy da rotina não é válido.", why,
                      "No campo Proxy do editor escreva http://usuario@proxy.suaempresa.com.br:3128 (usuário só se o proxy "
                      "pedir) e a senha em Segredos > Senha do Proxy, como você digita.")


def parse_proxy(value: str) -> Optional[Proxy]:
    """
    ``None`` when ``value`` is empty; a ``Proxy`` otherwise. Errors never repeat the value (it may hold a password).

    @pattern Value Object / Parser
    @governedBy AGENTS.md#segurança
    @preExecution ``value`` comes from the person's key ``WEB_PROXY``.
    @postExecution ``Proxy`` or ``PilotError INVALID_PROXY``.
    """
    text = (value or "").strip()
    if not text:
        return None
    parts = urlsplit(text if "://" in text else f"http://{text}")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 3128)
    except ValueError:
        raise _invalid("A porta não é um número entre 1 e 65535.") from None
    if parts.scheme not in SCHEMES:
        raise _invalid("Só proxies http:// e https:// são aceitos.")
    if not parts.hostname:
        raise _invalid("Falta o endereço do proxy.")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise _invalid("O endereço do proxy não pode ter caminho nem parâmetros.")
    return Proxy(parts.scheme, parts.hostname, port, unquote(parts.username or ""), unquote(parts.password or ""))


DEV_PROXY_ENV = "WEBPILOT_DEV_PROXY"


def _dev_allowed(proxy: Proxy) -> bool:
    """``host:port`` the operator allowed for local tests (``WEBPILOT_DEV_PROXY``, e.g. the tunnel of dev/proxy_local.py)."""
    allowed = {item.strip().lower() for item in os.environ.get(DEV_PROXY_ENV, "").split(",") if item.strip()}
    return f"{proxy.host.lower()}:{proxy.port}" in allowed


async def _public(proxy: Proxy) -> None:
    if _dev_allowed(proxy):
        return
    try:
        await resolve_public_async(f"http://{proxy.host}:{proxy.port}/")
    except PilotError:
        raise PilotError("PROXY_NOT_ALLOWED", f"O proxy {proxy.label} não é um endereço público.",
                         "O Web Pilot não usa endereços internos, nem como proxy.",
                         "Use o endereço público do proxy da empresa (o mesmo que funcionaria fora da rede "
                         "interna).") from None


async def proxy_from(secret: Optional[Callable[[str], str]], check: Callable[[Proxy], Any] = _public) -> Optional[Proxy]:
    """
    The person's proxy, checked; ``None`` when ``WEB_PROXY`` is not set. ``WEB_PROXY_PASSWORD`` gives the password
    as typed.

    @pattern Factory / Guard
    @governedBy AGENTS.md#segurança
    @preExecution ``secret`` reads the person's keys of this call.
    @postExecution ``Proxy`` pointing to a public address, or ``PilotError``.
    """
    def read(name: str) -> str:
        try:
            return str((secret(name) if secret else "") or "")
        except Exception:  # noqa: BLE001 - key not sent in this call
            return ""

    proxy = parse_proxy(read(PROXY_SECRET))
    password = read(PASSWORD_SECRET)
    if proxy is None:
        if password:
            raise _invalid("Há Senha do Proxy em Segredos, mas falta o endereço no campo Proxy do editor da rotina.")
        return None
    if password:
        if not proxy.username:
            raise _invalid("Há senha do proxy, mas falta o usuário no endereço (http://usuario@proxy:porta).")
        proxy = replace(proxy, password=password)  # the password field wins over one written in the address
    await check(proxy)
    return proxy


def proxy_failure(proxy: Proxy, detail: str) -> PilotError:
    """The navigation could not go through the proxy (down, wrong password, refused)."""
    return PilotError("PROXY_FAILED", f"A navegação não passou pelo proxy {proxy.label}.",
                      f"O proxy não respondeu ou recusou a conexão ({detail}).",
                      "Confira se o proxy está no ar e se o usuário no endereço e a Senha do Proxy estão certos. Para "
                      "navegar sem proxy, apague o campo Proxy do editor da rotina: o Web Pilot não acessa sem ele por conta "
                      "própria.")
