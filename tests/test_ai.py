# -*- coding: utf-8 -*-
"""tests/test_ai.py - The AI of the plugin is nexStudio's (contract 1.5): request shape, answers and refusals."""
import asyncio
import json
from types import SimpleNamespace
from typing import Any, Dict, List

import httpx
import pytest

from webpilot_core.ai import MODELS, AIConfig, CurrentCall, ai_config, choose, converse, parse_json
from webpilot_core.errors import PilotError

URL = "http://nexstudio.test/api/skills/host/v1/model/generate"
TOOLS = [{"name": "act", "description": "Age.", "parameters": {"type": "object", "properties": {"x": {"type": "string"}}}}]


def test_config_comes_only_from_the_call() -> None:
    assert ai_config(SimpleNamespace(model_url=URL, model_token="tok")) == AIConfig(URL, "tok")
    for call in (None, SimpleNamespace(model_url=URL, model_token=""), SimpleNamespace(model_url="", model_token="t")):
        with pytest.raises(PilotError) as err:
            ai_config(call)
        assert err.value.code == "AI_NOT_AVAILABLE"
    assert CurrentCall().model_token == ""  # outside a nexStudio call (Studio panel): nothing



def test_routine_picks_the_model_and_the_request_carries_it() -> None:
    call = SimpleNamespace(model_url=URL, model_token="tok")
    assert ai_config(choose(call, "gemini-3.5-pro")) == AIConfig(URL, "tok", "gemini-3.5-pro")
    assert ai_config(choose(call, None)).model == ""  # Padrão do nexStudio
    assert "" in MODELS and all(k.startswith("gemini-") for k in MODELS if k)
    with pytest.raises(PilotError) as err:
        choose(call, "gpt-5")
    assert err.value.code == "AI_MODEL_UNKNOWN"
    with pytest.raises(PilotError) as err:  # the choice never invents a token
        ai_config(choose(None, "gemini-3.5-pro"))
    assert err.value.code == "AI_NOT_AVAILABLE"
    sent: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"model": "gemini-3.5-pro", "parts": [{"text": "ok"}]})

    asyncio.run(converse(ai_config(choose(call, "gemini-3.5-pro")), "sis", [{"role": "user", "text": "oi"}],
                         transport=httpx.MockTransport(handler)))
    assert sent[0]["model"] == "gemini-3.5-pro"

def test_request_shape_and_tool_loop() -> None:
    sent: List[Dict[str, Any]] = []
    replies = [{"model": "gemini-3.8-flash", "parts": [{"functionCall": {"name": "act", "args": {"x": "1"}},
                                                         "thoughtSignature": "c2ln"}], "prompt_tokens": 3},
               {"model": "gemini-3.8-flash", "parts": [{"text": "pensando", "thought": True}, {"text": "feito"}]}]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer tok"
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=replies[len(sent) - 1])

    cfg, mock = AIConfig(URL, "tok"), httpx.MockTransport(handler)
    turn = asyncio.run(converse(cfg, "sis", [{"role": "user", "text": "oi"}], TOOLS, transport=mock))
    assert turn.calls == [{"id": "call_0", "name": "act", "args": {"x": "1"}}] and turn.usage["prompt_tokens"] == 3
    assert sent[0]["tools"][0]["parameters"]["type"] == "object" and sent[0]["system"] == "sis"
    assert set(sent[0]) == {"model", "system", "contents", "tool_mode", "max_output_tokens", "tools"}
    history = [{"role": "user", "text": "oi"}, turn.as_history(),
               {"role": "tool", "results": [{"id": "call_0", "name": "act", "result": {"ok": True}}]}]
    final = asyncio.run(converse(cfg, "sis", history, TOOLS, transport=mock))
    assert final.text == "feito" and sent[1]["contents"][1]["parts"][0]["thoughtSignature"] == "c2ln"
    assert sent[1]["contents"][2]["parts"][0]["functionResponse"]["name"] == "act"
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}


@pytest.mark.parametrize("status,code", [(401, "AI_TOKEN_EXPIRED"), (403, "AI_NOT_ENABLED"), (413, "AI_TOO_BIG"),
                                         (429, "AI_RATE_LIMITED"), (502, "AI_UNAVAILABLE")])
def test_refusals_of_nexstudio_become_actionable(status: int, code: str) -> None:
    mock = httpx.MockTransport(lambda _r: httpx.Response(status, json={"detail": "motivo do nexStudio"}))
    with pytest.raises(PilotError) as err:
        asyncio.run(converse(AIConfig(URL, "tok"), "s", [{"role": "user", "text": "oi"}], transport=mock))
    assert err.value.code == code and "motivo do nexStudio" in err.value.why and "tok" not in str(err.value.as_answer())
