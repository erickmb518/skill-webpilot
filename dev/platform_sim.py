# -*- coding: utf-8 -*-
"""
dev/platform_sim.py - The console's stand-in for nexStudio's AI (``POST /api/skills/host/v1/model/generate``, 1.5).

In nexStudio the model runs with the platform's configuration (Sistema) and the plugin never sees a key. Here, only for
local tests, the developer types a Gemini key on the console page; it stays in this process's memory, goes only to
Google and never reaches the plugin, which gets the same ``X-Model-Url`` and short ``X-Model-Token`` it gets in
nexStudio.
"""
import secrets
from typing import Any, Dict

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.8-flash"  # the platform default of nexStudio (libs/gemini_models.py)


def _upper_types(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {k: (v.upper() if k == "type" and isinstance(v, str) else _upper_types(v)) for k, v in schema.items()}
    if isinstance(schema, list):
        return [_upper_types(v) for v in schema]
    return schema


def _problem(status: int, detail: str) -> Response:
    return JSONResponse({"type": "about:blank", "status": status, "detail": detail}, status_code=status)


class PlatformModel:
    """Model endpoint and the per-process token handed to the plugin."""

    def __init__(self, base_url: str) -> None:
        self.url = f"{base_url}/api/model/generate"
        self.token = secrets.token_urlsafe(24)
        self.gemini_key = ""

    def headers(self) -> Dict[str, str]:
        """``X-Model-Url`` and ``X-Model-Token``, as nexStudio sends them on calls made for a person."""
        from nexstudio_skill.contract.tools import HEADER_MODEL_TOKEN, HEADER_MODEL_URL
        return {HEADER_MODEL_URL: self.url, HEADER_MODEL_TOKEN: self.token}

    async def generate(self, request: Request) -> Response:
        if request.headers.get("authorization", "") != f"Bearer {self.token}":
            return _problem(401, "Token de modelo ausente ou vencido.")
        if not self.gemini_key:
            return _problem(403, "Falta a Chave Gemini da IA da plataforma no console (Minhas Chaves). Como corrigir: "
                                 "cole uma chave do Google AI Studio no campo IA da Plataforma.")
        body = await request.json()
        model = str(body.get("model") or DEFAULT_MODEL)
        payload: Dict[str, Any] = {"contents": body.get("contents") or [],
                                   "generationConfig": {"maxOutputTokens": int(body.get("max_output_tokens") or 8192)}}
        if body.get("system"):
            payload["systemInstruction"] = {"parts": [{"text": body["system"]}]}
        if body.get("tools"):
            payload["tools"] = [{"functionDeclarations": [
                {"name": t["name"], "description": t.get("description", ""), "parameters": _upper_types(t.get("parameters"))}
                for t in body["tools"]]}]
            payload["toolConfig"] = {"functionCallingConfig": {"mode": body.get("tool_mode") or "AUTO"}}
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                resp = await client.post(GEMINI.format(model=model), json=payload, headers={"x-goog-api-key": self.gemini_key})
        except httpx.HTTPError as exc:
            return _problem(502, f"O modelo não respondeu ({type(exc).__name__}).")
        if resp.status_code >= 400:
            message = ""
            if "json" in resp.headers.get("content-type", ""):
                message = str((resp.json().get("error") or {}).get("message", ""))[:200]
            return _problem(502, f"O modelo '{model}' recusou ({resp.status_code}): {message}")
        data = resp.json()
        candidate = (data.get("candidates") or [{}])[0]
        meta = data.get("usageMetadata") or {}
        return JSONResponse({"model": model, "parts": (candidate.get("content") or {}).get("parts") or [],
                             "finish_reason": candidate.get("finishReason") or "",
                             "prompt_tokens": int(meta.get("promptTokenCount") or 0),
                             "completion_tokens": int(meta.get("candidatesTokenCount") or 0)
                             + int(meta.get("thoughtsTokenCount") or 0)})
