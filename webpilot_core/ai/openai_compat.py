# -*- coding: utf-8 -*-
"""
webpilot_core/ai/openai_compat.py - ChatGPT, Grok and Mistral through the chat completions format they share.

Tool results go as ``tool`` messages (text only); a screen image the model asked for goes right after, in a user
message, because these APIs do not take images inside tool results.
"""
import json
from typing import Any, Dict, List, Optional

import httpx

from webpilot_core.ai.config import AIConfig, by_status, unavailable


def _image(cfg: AIConfig, data: str, mime: str = "image/jpeg") -> Dict[str, Any]:
    url = f"data:{mime};base64,{data}"
    return {"type": "image_url", "image_url": url if cfg.provider.id == "mistral" else {"url": url}}


def to_messages(cfg: AIConfig, system: str, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Neutral history to chat completions messages."""
    out: List[Dict[str, Any]] = [{"role": "system", "content": system}]
    for item in messages:
        role = item.get("role")
        if role == "user":
            text = item.get("text") or ""
            out.append({"role": "user", "content": [{"type": "text", "text": text}, _image(cfg, item["image"], "image/png")]
                        if item.get("image") else text})
        elif role == "assistant":
            if item.get("provider") == cfg.provider.id and isinstance(item.get("raw"), dict):
                out.append({k: v for k, v in item["raw"].items() if v is not None})
                continue
            message: Dict[str, Any] = {"role": "assistant", "content": item.get("text") or ""}
            if item.get("calls"):
                message["tool_calls"] = [{"id": c["id"], "type": "function", "function": {
                    "name": c["name"], "arguments": json.dumps(c.get("args") or {}, ensure_ascii=False)}}
                    for c in item["calls"]]
            out.append(message)
        elif role == "tool":
            images = []
            for r in item.get("results") or []:
                out.append({"role": "tool", "tool_call_id": r["id"], "name": r["name"],
                            "content": json.dumps(r.get("result") or {}, ensure_ascii=False)})
                if r.get("image"):
                    images.append(_image(cfg, r["image"]))
            if images:
                out.append({"role": "user", "content": [{"type": "text", "text": "Imagem da tela que você pediu."}]
                            + images})
    return out


def _args(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


async def converse(cfg: AIConfig, system: str, messages: List[Dict[str, Any]],
                   tools: Optional[List[Dict[str, Any]]], want_json: bool, transport: Any = None) -> Any:
    """One request; see ``webpilot_core.ai.converse``."""
    from webpilot_core.ai import Turn
    body: Dict[str, Any] = {"model": cfg.model, "messages": to_messages(cfg, system, messages)}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                           "parameters": t.get("parameters") or {"type": "object"}}}
                         for t in tools]
    if want_json:
        body["response_format"] = {"type": "json_object"}
    kwargs = {"transport": transport} if transport is not None else {}
    try:
        async with httpx.AsyncClient(timeout=120, **kwargs) as client:
            resp = await client.post(cfg.provider.endpoint, json=body, headers={"Authorization": f"Bearer {cfg.key}"})
    except httpx.HTTPError as exc:
        raise unavailable(cfg, f"Falha de rede ({type(exc).__name__}).") from None
    if resp.status_code >= 400:
        detail = ""
        if "json" in resp.headers.get("content-type", ""):
            error = resp.json().get("error") if isinstance(resp.json(), dict) else None
            detail = str(error.get("message", "") if isinstance(error, dict) else error or "")[:200]
        raise by_status(cfg, resp.status_code, detail)
    data = resp.json()
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    calls = [{"id": c.get("id") or f"call_{i}", "name": (c.get("function") or {}).get("name", ""),
              "args": _args((c.get("function") or {}).get("arguments"))}
             for i, c in enumerate(message.get("tool_calls") or [])]
    content = message.get("content")
    text = content if isinstance(content, str) else "".join(p.get("text", "") for p in content or []
                                                            if isinstance(p, dict))
    usage = data.get("usage") or {}
    return Turn(text=text.strip(), calls=calls, raw=message, refused=choice.get("finish_reason") == "content_filter",
                usage={"model": data.get("model") or cfg.model, "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                       "completion_tokens": int(usage.get("completion_tokens") or 0)})
