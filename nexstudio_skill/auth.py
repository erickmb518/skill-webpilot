# -*- coding: utf-8 -*-
"""
nexstudio_skill/auth.py - Checks the call token nexStudio signs for every MCP call to the plugin.

nexStudio signs each call with Ed25519 (EdDSA) and publishes the public keys at
``<nexStudio>/.well-known/nexstudio-skills-jwks.json``. The gate refuses (401) any call to the MCP path without a valid
token: wrong signature, another plugin as audience, expired, another purpose, or an ``X-Tenant-Id`` header that differs
from the company inside the token. Company, user and role of the call come only from the token, never from arguments.
"""
import base64
import json
import os
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .contract.tools import (
    HEADER_CORRELATION, HEADER_HOST_TOKEN, HEADER_HOST_URL, HEADER_MODEL_TOKEN, HEADER_MODEL_URL, HEADER_TENANT,
    HEADER_USER_SECRETS,
)

ENV_JWKS_URL = "NEXSTUDIO_JWKS_URL"
ENV_PUBLIC_KEY = "NEXSTUDIO_PUBLIC_KEY"
ISSUER = "nexstudio"
PURPOSE_CALL = "skill_call"
PURPOSE_PANEL = "skill_panel"
JWKS_CACHE_SECONDS = 600


@dataclass(frozen=True)
class CallContext:
    """
    Who is calling, taken from the verified token and headers of the current MCP call.

    ``user`` is the token ``sub``: the person's nexID id (``usr_...``) when she entered by the nexID, her e-mail before
    that. ``email`` and ``perms`` (her ``estudio-ia:habilidades.*`` permissions) come with nexStudio C14; decide by
    ``perms``, not by the legacy ``role``. ``model_url`` and ``model_token`` come only when the manifest declares
    ``platform_model`` (contract 1.5): POST the conversation there with ``Authorization: Bearer <model_token>``.
    """

    tenant_id: str
    user: str
    role: str
    correlation_id: str
    host_url: str = ""
    host_token: str = ""
    email: str = ""
    perms: Tuple[str, ...] = ()
    secrets: Mapping[str, str] = field(default_factory=dict, repr=False)
    model_url: str = ""
    model_token: str = field(default="", repr=False)

    def secret(self, name: str) -> str:
        """The person's own key ``name`` (contract 1.4, ``user_secrets``); empty when she has not set it."""
        return str(self.secrets.get(name) or "")


@dataclass(frozen=True)
class PanelContext:
    """Who is using a plugin panel, taken from the verified panel token (``purpose=skill_panel``)."""

    tenant_id: str
    user: str
    role: str
    panel_id: str
    email: str = ""
    perms: Tuple[str, ...] = ()
    secrets: Mapping[str, str] = field(default_factory=dict, repr=False)
    # Contract 1.5, panels of hosted plugins that declare ``platform_model``: the AI of nexStudio for this person.
    model_url: str = ""
    model_token: str = field(default="", repr=False)

    def secret(self, name: str) -> str:
        """The person's own key ``name`` (sent by nexStudio only to panels of hosted plugins); empty otherwise."""
        return str(self.secrets.get(name) or "")


def user_secrets(header: str) -> Dict[str, str]:
    """
    Read ``X-User-Secrets`` (base64url of a JSON object ``{NAME: value}``, contract 1.4).

    @pattern Parser
    @governedBy docs/skills/CHANGELOG_CONTRATO.md
    @postExecution Only string values; anything malformed reads as no key (never raises, never logs the value).
    """
    raw = (header or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def _perms(claims: Dict[str, Any]) -> Tuple[str, ...]:
    valor = claims.get("perms")
    return tuple(str(p) for p in valor) if isinstance(valor, list) else ()


_current: ContextVar[Optional[CallContext]] = ContextVar("nexstudio_skill_call", default=None)


def current_call() -> CallContext:
    """
    Context of the MCP call being served.

    @pattern Context Object
    @governedBy docs/skills/MCP.md
    @preExecution Called inside a tool, behind ``TokenGate``.
    @postExecution The verified caller; raises ``RuntimeError`` outside a call.
    """
    ctx = _current.get()
    if ctx is None:
        raise RuntimeError("current_call() só funciona dentro de uma ferramenta chamada pelo nexStudio")
    return ctx


def _okp_key(jwk: Dict[str, Any]) -> Ed25519PublicKey:
    raw = base64.urlsafe_b64decode(jwk["x"] + "=" * (-len(jwk["x"]) % 4))
    return Ed25519PublicKey.from_public_bytes(raw)


class KeySet:
    """Public keys that may sign call tokens: fixed keys (tests, local) or the nexStudio JWKS (cached)."""

    def __init__(self, jwks_url: str = "", static: Optional[Dict[str, Ed25519PublicKey]] = None) -> None:
        self.jwks_url = jwks_url
        self.static: Dict[str, Ed25519PublicKey] = dict(static or {})
        self._fetched: Dict[str, Ed25519PublicKey] = {}
        self._fetched_at = 0.0

    @classmethod
    def from_env(cls) -> "KeySet":
        """``NEXSTUDIO_PUBLIC_KEY`` (PEM) and/or ``NEXSTUDIO_JWKS_URL``; at least one is required."""
        static: Dict[str, Ed25519PublicKey] = {}
        pem = os.environ.get(ENV_PUBLIC_KEY, "").strip()
        if pem:
            key = serialization.load_pem_public_key(pem.encode())
            if not isinstance(key, Ed25519PublicKey):
                raise RuntimeError(f"{ENV_PUBLIC_KEY} precisa ser uma chave pública Ed25519 (PEM)")
            static["*"] = key
        return cls(os.environ.get(ENV_JWKS_URL, "").strip(), static)

    def trust(self, key: Ed25519PublicKey, kid: str = "*") -> None:
        """Trust one more public key (used by the local validator and tests)."""
        self.static[kid] = key

    @property
    def configured(self) -> bool:
        return bool(self.static or self.jwks_url)

    async def _refresh(self) -> None:
        async with httpx.AsyncClient(timeout=10) as http:
            response = await http.get(self.jwks_url)
            response.raise_for_status()
        keys: List[Dict[str, Any]] = response.json().get("keys", [])
        self._fetched = {k["kid"]: _okp_key(k) for k in keys if k.get("kty") == "OKP" and k.get("kid")}
        self._fetched_at = time.monotonic()

    async def candidates(self, kid: Optional[str]) -> List[Ed25519PublicKey]:
        """Keys to try for a token with header ``kid`` (refreshes the JWKS once for an unknown ``kid``)."""
        found = [k for name, k in self.static.items() if name in ("*", kid)]
        if self.jwks_url:
            stale = time.monotonic() - self._fetched_at > JWKS_CACHE_SECONDS
            if stale or (kid and kid not in self._fetched):
                await self._refresh()
            if kid in self._fetched:
                found.append(self._fetched[kid])
        return found


class TokenRefused(Exception):
    """The call token is missing or invalid."""


async def verify_call(keys: KeySet, skill_id: str, headers: Dict[str, str]) -> CallContext:
    """
    Verify the call token of one request.

    @pattern Guard
    @governedBy docs/skills/MCP.md
    @preExecution Lower-case request headers; the skill id is the expected audience.
    @postExecution ``CallContext``; raises ``TokenRefused`` with the reason otherwise.
    """
    claims = await _verified_claims(keys, skill_id, headers.get("authorization", ""))
    if claims.get("purpose") != PURPOSE_CALL:
        raise TokenRefused("finalidade do token diferente de skill_call")
    tenant = str(claims.get("tenant_id") or "")
    if not tenant or tenant != headers.get(HEADER_TENANT.lower(), ""):
        raise TokenRefused("empresa do token diferente do cabeçalho X-Tenant-Id")
    return CallContext(tenant_id=tenant, user=str(claims.get("sub") or ""), role=str(claims.get("role") or ""),
                       correlation_id=headers.get(HEADER_CORRELATION.lower(), str(claims.get("correlation_id", ""))),
                       host_url=headers.get(HEADER_HOST_URL.lower(), ""),
                       host_token=headers.get(HEADER_HOST_TOKEN.lower(), ""),
                       email=str(claims.get("email") or ""), perms=_perms(claims),
                       secrets=user_secrets(headers.get(HEADER_USER_SECRETS.lower(), "")),
                       model_url=headers.get(HEADER_MODEL_URL.lower(), ""),
                       model_token=headers.get(HEADER_MODEL_TOKEN.lower(), ""))


async def verify_panel(keys: KeySet, skill_id: str, authorization: str, secrets_header: str = "",
                       model_url: str = "", model_token: str = "") -> PanelContext:
    """
    Verify the token a panel of this plugin got from nexStudio (``Authorization: Bearer <token>``).

    @pattern Guard
    @governedBy docs/skills/TELAS.md
    @preExecution The ``Authorization`` header of a request made by the panel page to its own plugin.
    @postExecution ``PanelContext``; raises ``TokenRefused`` for a call token, another plugin, expiry or bad signature.
    """
    claims = await _verified_claims(keys, skill_id, authorization)
    if claims.get("purpose") != PURPOSE_PANEL:
        raise TokenRefused("finalidade do token diferente de skill_panel")
    tenant = str(claims.get("tenant_id") or "")
    if not tenant:
        raise TokenRefused("token sem empresa")
    return PanelContext(tenant_id=tenant, user=str(claims.get("sub") or ""), role=str(claims.get("role") or ""),
                        panel_id=str(claims.get("panel_id") or ""), email=str(claims.get("email") or ""),
                        perms=_perms(claims), secrets=user_secrets(secrets_header), model_url=model_url,
                        model_token=model_token)


async def _verified_claims(keys: KeySet, skill_id: str, auth: str) -> Dict[str, Any]:
    if not auth.lower().startswith("bearer "):
        raise TokenRefused("sem token")
    token = auth[7:].strip()
    try:
        kid = jwt.get_unverified_header(token).get("kid")
    except jwt.PyJWTError:
        raise TokenRefused("token ilegível") from None
    claims: Optional[Dict[str, Any]] = None
    for key in await keys.candidates(kid):
        try:
            claims = jwt.decode(token, key, algorithms=["EdDSA"], audience=skill_id, issuer=ISSUER,
                                options={"require": ["exp", "iat", "aud", "iss"]})
            break
        except jwt.InvalidSignatureError:
            continue
        except jwt.PyJWTError as exc:
            raise TokenRefused(exc.__class__.__name__) from None
    if claims is None:
        raise TokenRefused("assinatura não confere com nenhuma chave do nexStudio")
    return claims


class TokenGate:
    """ASGI middleware: every request to the MCP path needs a valid call token (401 otherwise)."""

    def __init__(self, app: Any, keys: KeySet, skill_id: str, mcp_path: str) -> None:
        self.app, self.keys, self.skill_id, self.mcp_path = app, keys, skill_id, mcp_path.rstrip("/")

    async def _refuse(self, send: Any, reason: str) -> None:
        body = json.dumps({"type": "about:blank", "title": "Unauthorized", "status": 401,
                           "detail": f"Chamada recusada: {reason}. Como corrigir: chame pelo nexStudio, que assina "
                                     "cada chamada com um token curto."}, ensure_ascii=False).encode()
        await send({"type": "http.response.start", "status": 401, "headers": [
            (b"content-type", b"application/problem+json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(self.mcp_path):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        try:
            ctx = await verify_call(self.keys, self.skill_id, headers)
        except TokenRefused as exc:
            return await self._refuse(send, str(exc))
        except httpx.HTTPError:
            return await self._refuse(send, "chaves do nexStudio indisponíveis")
        token = _current.set(ctx)
        try:
            await self.app(scope, receive, send)
        finally:
            _current.reset(token)
