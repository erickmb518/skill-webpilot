# -*- coding: utf-8 -*-
"""
nexstudio_skill/local_client.py - ``PluginClient`` of the local validation: talks to the plugin like nexStudio does.

It signs call tokens with a key made for the validation (the plugin trusts its public key), including the deliberately
bad tokens of the ``conn.*`` checks, and speaks MCP over plain JSON-RPC (stateless Streamable HTTP, JSON answers).
"""
import itertools
import json
import time
import uuid
from typing import Any, Dict, List, Optional

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .auth import ISSUER, PURPOSE_CALL
from .contract.manifest import MANIFEST_PATH
from .contract.tools import HEADER_CORRELATION, HEADER_TENANT, ToolInfo
from .contract.validation.protocols import ToolCallOutcome

LOCAL_TENANT = "local-test"
PROTOCOL_VERSION = "2025-06-18"


class LocalPluginClient:
    """The plugin as the validation sees it, reached at ``base_url``."""

    def __init__(self, base_url: str, key: Ed25519PrivateKey, kid: str = "local") -> None:
        self.base_url = base_url.rstrip("/")
        self.key, self.kid = key, kid
        self.skill_id = ""
        self.mcp_path = "/mcp"
        self.correlation_id = f"local-validation:{uuid.uuid4().hex[:12]}"
        self._ids = itertools.count(1)
        self._instructions = ""

    def token(self, *, audience: Optional[str] = None, ttl: int = 300, purpose: str = PURPOSE_CALL,
              tenant: str = LOCAL_TENANT) -> str:
        """A call token signed by the validation key."""
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": audience if audience is not None else self.skill_id, "purpose": purpose,
                  "tenant_id": tenant, "sub": "validador", "role": "admin", "correlation_id": self.correlation_id,
                  "iat": now, "exp": now + ttl, "jti": uuid.uuid4().hex}
        return jwt.encode(claims, self.key, algorithm="EdDSA", headers={"kid": self.kid})

    def headers(self, variant: str = "valid", extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {HEADER_TENANT: LOCAL_TENANT, HEADER_CORRELATION: self.correlation_id,
                   "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL_VERSION}
        if variant == "tenant_mismatch":
            headers[HEADER_TENANT] = "outra-empresa"
        if variant != "none":
            audience = "nexstudio-other-skill" if variant == "wrong_audience" else None
            headers["Authorization"] = f"Bearer {self.token(audience=audience, ttl=-120 if variant == 'expired' else 300)}"
        return {**headers, **(extra or {})}

    async def fetch_manifest(self) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=10) as http:
            response = await http.get(f"{self.base_url}{MANIFEST_PATH}")
        response.raise_for_status()
        raw = response.json()
        if isinstance(raw, dict):
            self.skill_id = str(raw.get("id") or "")
            path = (raw.get("mcp") or {}).get("path") if isinstance(raw.get("mcp"), dict) else None
            if isinstance(path, str) and path.startswith("/"):
                self.mcp_path = path
        return raw

    async def fetch_doc(self, path: str) -> Optional[str]:
        async with httpx.AsyncClient(timeout=10) as http:
            response = await http.get(f"{self.base_url}/{path.lstrip('/')}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.text

    async def rpc(self, method: str, params: Dict[str, Any], *, variant: str = "valid",
                  extra: Optional[Dict[str, str]] = None, timeout: float = 15.0) -> httpx.Response:
        """One JSON-RPC request to the MCP endpoint (raw response)."""
        body = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        async with httpx.AsyncClient(timeout=timeout) as http:
            return await http.post(f"{self.base_url}{self.mcp_path}", json=body, headers=self.headers(variant, extra))

    @staticmethod
    def _result(response: httpx.Response) -> Dict[str, Any]:
        response.raise_for_status()
        text = response.text
        if response.headers.get("content-type", "").startswith("text/event-stream"):
            text = next(line[5:] for line in text.splitlines() if line.startswith("data:"))
        payload = json.loads(text)
        if "error" in payload:
            raise RuntimeError(f"erro MCP {payload['error'].get('code')}: {payload['error'].get('message')}")
        return payload["result"]

    async def _initialize(self) -> None:
        result = self._result(await self.rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "nexstudio-skill-validator", "version": "1.0"}}))
        self._instructions = result.get("instructions") or ""

    async def list_tools(self) -> List[ToolInfo]:
        await self._initialize()
        result = self._result(await self.rpc("tools/list", {}))
        return [ToolInfo(name=t["name"], description=t.get("description") or "", input_schema=t.get("inputSchema") or {},
                         meta=t.get("_meta") or {}) for t in result.get("tools", [])]

    async def server_instructions(self) -> str:
        return self._instructions

    async def call_tool(self, name: str, arguments: Dict[str, Any], *, token: str = "valid",
                        extra_headers: Optional[Dict[str, str]] = None) -> ToolCallOutcome:
        started = time.monotonic()
        response = await self.rpc("tools/call", {"name": name, "arguments": arguments}, variant=token,
                                  extra=extra_headers)
        elapsed = time.monotonic() - started
        if response.status_code in (401, 403):
            return ToolCallOutcome(ok=False, auth_rejected=True, error=str(response.status_code), elapsed_seconds=elapsed)
        try:
            result = self._result(response)
        except (httpx.HTTPError, RuntimeError, ValueError, StopIteration) as exc:
            return ToolCallOutcome(ok=False, error=str(exc), elapsed_seconds=elapsed)
        text = "".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
        structured = result.get("structuredContent")
        if structured is None and text:
            try:
                parsed = json.loads(text)
                structured = parsed if isinstance(parsed, dict) else None
            except ValueError:
                structured = None
        if result.get("isError"):
            return ToolCallOutcome(ok=False, error=text or "erro da ferramenta", elapsed_seconds=elapsed)
        return ToolCallOutcome(ok=True, structured=structured, elapsed_seconds=elapsed)
