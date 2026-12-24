# -*- coding: utf-8 -*-
"""
webpilot_core/ai/platform.py - Calls ``POST /api/skills/host/v1/model/generate`` of nexStudio (contract 1.5).

The body is the Gemini conversation; the answer brings the model's parts as they came (thought signatures included),
sent back unchanged in the next turn. nexStudio records the cost itself: the plugin does not report this usage again.
"""
from typing import Any, Dict, List, Optional

import httpx

from webpilot_core.ai.config import AIConfig, by_status, unavailable

PROVIDER = "nexstudio"
REFUSED = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY"}


def to_contents(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Neutral history to Gemini ``contents``."""
    out: List[Dict[str, Any]] = []
    for item in messages:
        role = item.get("role")
        if role == "user":
            parts = [{"inlineData": {"mimeType": "image/png", "data": item["image"]}}] if item.get("image") else []
            out.append({"role": "user", "parts": parts + [{"text": item.get("text") or ""}]})
        elif role == "assistant":
            if item.get("provider") == PROVIDER and isinstance(item.get("raw"), list) and item["raw"]:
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


def _detail(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return ""
    detail = body.get("detail") if isinstance(body, dict) else ""
    return str(detail if isinstance(detail, str) else (body.get("title") or ""))[:300]


async def converse(cfg: AIConfig, system: str, messages: List[Dict[str, Any]],
                   tools: Optional[List[Dict[str, Any]]], want_json: bool, transport: Any = None) -> Any:
    """One model call; see ``webpilot_core.ai.converse``."""
    from webpilot_core.ai import Turn
    if want_json:
        system += "\nResponda só com um objeto JSON válido, sem texto antes ou depois."
    body: Dict[str, Any] = {"model": cfg.model, "system": system, "contents": to_contents(messages),
                            "tool_mode": "AUTO", "max_output_tokens": 8192}
    if tools:
        body["tools"] = [{"name": t["name"], "description": t.get("description", ""),
                          "parameters": t.get("parameters") or {"type": "object", "properties": {}}} for t in tools]
    kwargs = {"transport": transport} if transport is not None else {}
    try:
        async with httpx.AsyncClient(timeout=150, **kwargs) as client:
            resp = await client.post(cfg.url, json=body, headers={"Authorization": f"Bearer {cfg.token}"})
    except httpx.HTTPError as exc:
        raise unavailable(f"Falha de rede ao chamar o nexStudio ({type(exc).__name__}).") from None
    if resp.status_code >= 400:
        raise by_status(resp.status_code, _detail(resp))
    try:
        data = resp.json()
    except ValueError:
        raise unavailable("A resposta do nexStudio não veio em JSON.") from None
    parts = [p for p in data.get("parts") or [] if isinstance(p, dict)]
    calls = [{"id": p["functionCall"].get("id") or f"call_{i}", "name": p["functionCall"].get("name", ""),
              "args": dict(p["functionCall"].get("args") or {})}
             for i, p in enumerate(parts) if isinstance(p.get("functionCall"), dict)]
    text = "".join(str(p.get("text", "")) for p in parts if not p.get("thought")).strip()
    return Turn(text=text, calls=calls, raw=parts, refused=str(data.get("finish_reason") or "") in REFUSED,
                usage={"model": str(data.get("model") or ""), "prompt_tokens": int(data.get("prompt_tokens") or 0),
                       "completion_tokens": int(data.get("completion_tokens") or 0)})
