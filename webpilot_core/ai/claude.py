# -*- coding: utf-8 -*-
"""
webpilot_core/ai/claude.py - Claude through the official Anthropic SDK (Messages API with tool use).

The assistant content comes back to the same model unchanged (it may carry thinking blocks the API asks to keep in a
tool loop). Default models get the server-side fallback for policy refusals, so a declined turn is retried on the
model Anthropic picks instead of stopping.
"""
import json
from typing import Any, Dict, List, Optional

import anthropic

from webpilot_core.ai.config import AIConfig, by_status, model_missing, rate_limited, rejected, unavailable

MAX_TOKENS = 16000
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5"}
EFFORT_PREFIXES = ("claude-opus-5", "claude-sonnet-5", "claude-fable-5", "claude-haiku-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"
BASE_URL = "https://api.anthropic.com"  # fixed: an ANTHROPIC_BASE_URL in the environment never gets the person's key


def _tool_result(item: Dict[str, Any]) -> Dict[str, Any]:
    content: List[Dict[str, Any]] = [{"type": "text", "text": json.dumps(item.get("result") or {}, ensure_ascii=False)}]
    if item.get("image"):
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": item["image"]}})
    return {"type": "tool_result", "tool_use_id": item["id"], "content": content}


def to_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Neutral history to Messages API messages."""
    out: List[Dict[str, Any]] = []
    for item in messages:
        role = item.get("role")
        if role == "user":
            content: Any = item.get("text") or ""
            if item.get("image"):
                content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                        "data": item["image"]}}, {"type": "text", "text": content}]
            out.append({"role": "user", "content": content})
        elif role == "assistant":
            if item.get("provider") == "claude" and item.get("raw"):
                out.append({"role": "assistant", "content": item["raw"]})
                continue
            blocks: List[Dict[str, Any]] = [{"type": "text", "text": item["text"]}] if item.get("text") else []
            blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c.get("args") or {}}
                       for c in item.get("calls") or []]
            out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "(sem resposta)"}]})
        elif role == "tool":
            out.append({"role": "user", "content": [_tool_result(r) for r in item.get("results") or []]})
    return out


def _request(cfg: AIConfig, system: str, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]],
             want_json: bool) -> Dict[str, Any]:
    body: Dict[str, Any] = {"model": cfg.model, "max_tokens": MAX_TOKENS, "messages": to_messages(messages),
                            "system": system + ("\nResponda só com um objeto JSON, sem texto antes ou depois."
                                                if want_json else "")}
    if tools:
        body["tools"] = [{"name": t["name"], "description": t.get("description", ""),
                          "input_schema": t.get("parameters") or {"type": "object", "properties": {}}} for t in tools]
    if cfg.model.startswith(EFFORT_PREFIXES):
        body["output_config"] = {"effort": "medium"}
    return body


async def converse(cfg: AIConfig, system: str, messages: List[Dict[str, Any]],
                   tools: Optional[List[Dict[str, Any]]], want_json: bool, transport: Any = None) -> Any:
    """One request to Claude; see ``webpilot_core.ai.converse``."""
    from webpilot_core.ai import Turn
    extra = {"http_client": anthropic.DefaultAsyncHttpxClient(transport=transport)} if transport is not None else {}
    client = anthropic.AsyncAnthropic(api_key=cfg.key, base_url=BASE_URL, max_retries=1, timeout=120, **extra)
    body = _request(cfg, system, messages, tools, want_json)
    try:
        if cfg.model in FALLBACK_MODELS:
            resp = await client.beta.messages.create(**body, betas=[FALLBACK_BETA], fallbacks="default")
        else:
            resp = await client.messages.create(**body)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        raise rejected(cfg) from None
    except anthropic.NotFoundError:
        raise model_missing(cfg) from None
    except anthropic.RateLimitError:
        raise rate_limited(cfg) from None
    except anthropic.APIStatusError as exc:
        raise by_status(cfg, exc.status_code, str(exc.message)[:200]) from None
    except anthropic.APIConnectionError as exc:
        raise unavailable(cfg, f"Falha de rede ({type(exc).__name__}).") from None
    finally:
        await client.close()
    blocks = list(resp.content or [])
    text = "".join(getattr(b, "text", "") for b in blocks if b.type == "text").strip()
    calls = [{"id": b.id, "name": b.name, "args": dict(b.input or {})} for b in blocks if b.type == "tool_use"]
    usage = resp.usage
    return Turn(text=text, calls=calls, refused=resp.stop_reason == "refusal",
                raw=[b.model_dump(mode="json", by_alias=True, exclude_none=True) for b in blocks],
                usage={"model": resp.model, "prompt_tokens": int(usage.input_tokens or 0),
                       "completion_tokens": int(usage.output_tokens or 0)})
