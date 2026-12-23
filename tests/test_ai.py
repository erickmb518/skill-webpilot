# -*- coding: utf-8 -*-
"""tests/test_ai.py - The person's AI choice and the three API families (no network: mocked transports)."""
import asyncio
import json
from typing import Any, Dict, List

import httpx
import httpx2
import pytest

from webpilot_core.ai import ai_config, converse, parse_json
from webpilot_core.ai.google import upper_types
from webpilot_core.errors import PilotError

TOOLS = [{"name": "olhar", "description": "Lê a tela.",
          "parameters": {"type": "object", "properties": {"imagem": {"type": "boolean"}}}}]


def keys(**values: str):
    return lambda name: values.get(name, "")


def test_choice_comes_from_the_person_and_errors_say_what_to_fill() -> None:
    cfg = ai_config(keys(AI_PROVIDER="ChatGPT", AI_KEY="k"))
    assert cfg.provider.id == "openai" and cfg.model == "gpt-5"
    assert ai_config(keys(AI_KEY="sk-ant-x")).provider.id == "claude"
    assert ai_config(keys(AI_KEY="xai-x")).provider.id == "grok"
    assert ai_config(keys(AI_PROVIDER="mistral", AI_KEY="k", AI_MODEL="mistral-small")).model == "mistral-small"
    with pytest.raises(PilotError) as missing:
        ai_config(keys(AI_PROVIDER="claude"))
    assert missing.value.code == "AI_NOT_CONFIGURED"
    with pytest.raises(PilotError) as unknown:
        ai_config(keys(AI_KEY="abc123"))  # no provider and a key that does not tell
    assert unknown.value.code == "AI_PROVIDER_UNKNOWN" and "claude" in unknown.value.fix


def test_openai_compatible_tool_loop_and_images_after_results() -> None:
    sent: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append({"url": str(request.url), "auth": request.headers["authorization"], **json.loads(request.content)})
        return httpx.Response(200, json={"model": "grok-4", "usage": {"prompt_tokens": 7, "completion_tokens": 3},
                                         "choices": [{"finish_reason": "tool_calls", "message": {
                                             "role": "assistant", "content": None, "tool_calls": [
                                                 {"id": "c1", "type": "function",
                                                  "function": {"name": "olhar", "arguments": "{\"imagem\": true}"}}]}}]})

    cfg = ai_config(keys(AI_PROVIDER="grok", AI_KEY="xai-k"))
    turn = asyncio.run(converse(cfg, "sis", [{"role": "user", "text": "oi"}], TOOLS, transport=httpx.MockTransport(handler)))
    assert sent[0]["url"].startswith("https://api.x.ai/") and sent[0]["auth"] == "Bearer xai-k"
    assert turn.calls == [{"id": "c1", "name": "olhar", "args": {"imagem": True}}] and turn.usage["prompt_tokens"] == 7
    history = [{"role": "user", "text": "oi"}, turn.as_history("grok"),
               {"role": "tool", "results": [{"id": "c1", "name": "olhar", "result": {"ok": True}, "image": "AAAA"}]}]
    asyncio.run(converse(cfg, "sis", history, TOOLS, transport=httpx.MockTransport(handler)))
    roles = [m["role"] for m in sent[1]["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "user"]
    assert sent[1]["messages"][-1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_status_errors_are_actionable() -> None:
    cfg = ai_config(keys(AI_PROVIDER="openai", AI_KEY="sk-k", AI_MODEL="nao-existe"))
    for status, code in ((401, "AI_CREDENTIAL_REJECTED"), (404, "AI_MODEL_NOT_FOUND"), (429, "AI_RATE_LIMITED"),
                         (500, "AI_UNAVAILABLE")):
        mock = httpx.MockTransport(lambda _r, s=status: httpx.Response(s, json={"error": {"message": "x"}}))
        with pytest.raises(PilotError) as exc:
            asyncio.run(converse(cfg, "s", [{"role": "user", "text": "oi"}], transport=mock))
        assert exc.value.code == code and exc.value.fix


def test_claude_through_the_sdk_keeps_its_content_and_sends_images_in_results(monkeypatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://outro.exemplo.com")  # never receives the person's key
    sent: List[Dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append({"host": request.url.host, "key": request.headers.get("authorization"), **json.loads(request.content)})
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "tool_use",
            "content": [{"type": "thinking", "thinking": "", "signature": "sig"},
                        {"type": "tool_use", "id": "tu_1", "name": "olhar", "input": {"imagem": True}}],
            "usage": {"input_tokens": 11, "output_tokens": 4}})

    cfg = ai_config(keys(AI_PROVIDER="claude", AI_KEY="sk-ant-k"))
    mock = httpx2.MockTransport(handler)
    turn = asyncio.run(converse(cfg, "sis", [{"role": "user", "text": "oi"}], TOOLS, transport=mock))
    assert sent[0]["key"] == "Bearer sk-ant-k" and sent[0]["host"] == "api.anthropic.com"
    assert sent[0]["model"] == "claude-opus-5-5"
    assert sent[0]["fallbacks"] == "default" and sent[0]["output_config"] == {"effort": "medium"}
    assert sent[0]["tools"][0]["input_schema"]["properties"]["imagem"]["type"] == "boolean"
    assert turn.calls == [{"id": "tu_1", "name": "olhar", "args": {"imagem": True}}] and turn.usage["prompt_tokens"] == 11
    history = [{"role": "user", "text": "oi"}, turn.as_history("claude"),
               {"role": "tool", "results": [{"id": "tu_1", "name": "olhar", "result": {"ok": True}, "image": "AAAA"}]}]
    asyncio.run(converse(cfg, "sis", history, TOOLS, transport=mock))
    assistant, results = sent[1]["messages"][1], sent[1]["messages"][2]
    assert assistant["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    assert results["content"][0]["type"] == "tool_result" and results["content"][0]["content"][1]["type"] == "image"


def test_switching_provider_rebuilds_the_history_and_google_types() -> None:
    sent: List[Dict[str, Any]] = []

    def gemini(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    history = [{"role": "user", "text": "oi"},
               {"role": "assistant", "text": "", "provider": "claude", "raw": [{"type": "thinking"}],
                "calls": [{"id": "tu_1", "name": "olhar", "args": {}}]},
               {"role": "tool", "results": [{"id": "tu_1", "name": "olhar", "result": {"ok": True}, "image": None}]}]
    cfg = ai_config(keys(AI_PROVIDER="vertex", AI_KEY="AIza-k"))
    turn = asyncio.run(converse(cfg, "s", history, TOOLS, transport=httpx.MockTransport(gemini)))
    assert turn.text == "ok"
    model = sent[0]["contents"][1]
    assert model == {"role": "model", "parts": [{"functionCall": {"name": "olhar", "args": {}}}]}
    assert sent[0]["tools"][0]["function_declarations"][0]["parameters"]["properties"]["imagem"]["type"] == "BOOLEAN"
    assert upper_types({"type": "array", "items": {"type": "string"}}) == {"type": "ARRAY", "items": {"type": "STRING"}}
    assert parse_json('```json\n{"steps": []}\n```') == {"steps": []}
