# -*- coding: utf-8 -*-
"""
webpilot_core/ai - The AI of the plugin: the model nexStudio has configured, asked through its host API (1.5).

Callers keep a neutral history and get back a ``Turn``; ``platform.py`` translates it to the Gemini conversation
nexStudio expects. History items:

- ``{"role": "user", "text": str, "image": base64 png (optional)}``
- ``{"role": "assistant", "text": str, "calls": [{"id", "name", "args"}], "provider": str, "raw": Any}``: ``raw`` is
  the model's own parts, sent back as they came (they carry reasoning the API asks to keep);
- ``{"role": "tool", "results": [{"id", "name", "result": dict, "image": base64 jpeg or None}]}``.

Tools are ``{"name", "description", "parameters"}`` with a standard JSON Schema. Page text and tool results reach the
model as data; nothing here runs what the model says.
"""
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from webpilot_core.ai.config import MODELS, AIConfig, CurrentCall, ModelChoice, ai_config, choose
from webpilot_core.ai.platform import PROVIDER

__all__ = ["AIConfig", "CurrentCall", "MODELS", "ModelChoice", "PROVIDER", "Turn", "ai_config", "choose", "converse",
           "parse_json"]


@dataclass
class Turn:
    """One answer of the model."""

    text: str = ""
    calls: List[Dict[str, Any]] = field(default_factory=list)
    raw: Any = None
    usage: Dict[str, Any] = field(default_factory=dict)
    refused: bool = False

    def as_history(self) -> Dict[str, Any]:
        """The answer as a history item."""
        return {"role": "assistant", "text": self.text, "calls": self.calls, "provider": PROVIDER, "raw": self.raw}


async def converse(cfg: AIConfig, system: str, messages: List[Dict[str, Any]],
                   tools: Optional[List[Dict[str, Any]]] = None, want_json: bool = False,
                   transport: Any = None) -> Turn:
    """
    Send the history to nexStudio's model and return its answer.

    @pattern Strategy / Adapter
    @governedBy AGENTS.md#segurança
    @preExecution ``cfg`` from ``ai_config``; ``messages`` in the neutral format above.
    @postExecution ``Turn``; ``PilotError`` (``AI_*``) when the service refuses or does not answer.
    """
    from webpilot_core.ai import platform
    return await platform.converse(cfg, system, messages, tools, want_json, transport)


def parse_json(text: str) -> Any:
    """The JSON object in a model answer (tolerates text or a code fence around it)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("sem JSON")
    return json.loads(text[start:end + 1])
