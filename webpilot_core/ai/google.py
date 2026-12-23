# -*- coding: utf-8 -*-
"""
webpilot_core/ai/google.py - Gemini (Google AI Studio key) and Vertex AI (express mode key), both ``generateContent``.

The model's own parts come back unchanged to the same provider (they carry the thought signatures the API asks to
keep with function calls).
"""
from typing import Any, Dict, List, Optional

import httpx

from webpilot_core.ai.config import AIConfig, by_status, rejected, unavailable

REFUSED = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"}


def upper_types(schema: Any) -> Any:
    """JSON Schema with the type names this API expects (``STRING``, ``OBJECT``...)."""
    if isinstance(schema, dict):
        return {k: (v.upper() if k == "type" and isinstance(v, str) else upper_types(v)) for k, v in schema.items()}
    if isinstance(schema, list):
        return [upper_types(v) for v in schema]
    return schema


def to_contents(cfg: AIConfig, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Neutral history to ``contents``."""
    out: List[Dict[str, Any]] = []
    for item in messages:
        role = item.get("role")
        if role == "user":
            parts = [{"inlineData": {"mimeType": "image/png", "data": item["image"]}}] if item.get("image") else []
            out.append({"role": "user", "parts": parts + [{"text": item.get("text") or ""}]})
        elif role == "assistant":
            if item.get("provider") == cfg.provider.id and isinstance(item.get("raw"), list):
                out.append({"role": "model", "parts": item["raw"]})
                continue
            parts: List[Dict[str, Any]] = [{"text": item["text"]}] if item.get("text") else []
            parts += [{"functionCall": {"name": c["name"], "args": c.get("args") or {}}} for c in item.get("calls") or []]
            out.append({"role": "model", "parts": parts or [{"text": "(sem resposta)"}]})
        elif role == "tool":
            parts = [{"functionResponse": {"name": r["name"], "response": r.get("result") or {}}}
                     for r in item.get("results") or []]
            parts += [{"inlineData": {"mimeType": "image/jpeg", "data": r["image"]}}
                      for r in item.get("results") or [] if r.get("image")]
            out.append({"role": "user", "parts": parts})
    return out


async def converse(cfg: AIConfig, system: str, messages: List[Dict[str, Any]],
                   tools: Optional[List[Dict[str, Any]]], want_json: bool, transport: Any = None) -> Any:
    """One request; see ``webpilot_core.ai.converse``."""
    from webpilot_core.ai import Turn
    body: Dict[str, Any] = {"system_instruction": {"parts": [{"text": system}]},
                            "contents": to_contents(cfg, messages), "generationConfig": {"temperature": 0.2}}
    if tools:
        body["tools"] = [{"function_declarations": [
            {"name": t["name"], "description": t.get("description", ""),
             "parameters": upper_types(t.get("parameters") or {"type": "object", "properties": {}})} for t in tools]}]
    if want_json:
        body["generationConfig"]["responseMimeType"] = "application/json"
    kwargs = {"transport": transport} if transport is not None else {}
    try:
        async with httpx.AsyncClient(timeout=120, **kwargs) as client:
            resp = await client.post(cfg.provider.endpoint.format(model=cfg.model), json=body,
                                     headers={"x-goog-api-key": cfg.key})
    except httpx.HTTPError as exc:
        raise unavailable(cfg, f"Falha de rede ({type(exc).__name__}).") from None
    if resp.status_code >= 400:
        detail = ""
        if "json" in resp.headers.get("content-type", ""):
            detail = str((resp.json().get("error") or {}).get("message", ""))[:200]
        if resp.status_code == 400 and "API key" in detail:
            raise rejected(cfg)
        raise by_status(cfg, resp.status_code, detail)
    data = resp.json()
    candidate = (data.get("candidates") or [{}])[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    calls = [{"id": p["functionCall"].get("id") or f"call_{i}", "name": p["functionCall"].get("name", ""),
              "args": dict(p["functionCall"].get("args") or {})}
             for i, p in enumerate(parts) if "functionCall" in p]
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    meta = data.get("usageMetadata") or {}
    refused = candidate.get("finishReason") in REFUSED or bool((data.get("promptFeedback") or {}).get("blockReason"))
    return Turn(text=text, calls=calls, raw=parts, refused=refused,
                usage={"model": cfg.model, "prompt_tokens": int(meta.get("promptTokenCount") or 0),
                       "completion_tokens": int(meta.get("candidatesTokenCount") or 0)})

