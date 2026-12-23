# -*- coding: utf-8 -*-
"""
webpilot_core/ai - One way to talk to the AI the person chose (Claude, ChatGPT, Grok, Mistral, Gemini or Vertex AI).

Callers keep a provider-neutral history and get back a ``Turn``; each adapter translates to its own API. History items:

- ``{"role": "user", "text": str, "image": base64 png (optional)}``
- ``{"role": "assistant", "text": str, "calls": [{"id", "name", "args"}], "provider": str, "raw": Any}``: ``raw`` is
  the provider's own message, sent back as is to the same provider (it carries reasoning the API asks to keep);
- ``{"role": "tool", "results": [{"id", "name", "result": dict, "image": base64 jpeg or None}]}``.

Tools are ``{"name", "description", "parameters"}`` with a standard JSON Schema. Page text and tool results reach the
model as data; nothing here runs what the model says.
"""
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from webpilot_core.ai.config import AIConfig, PROVIDERS, ai_config

__all__ = ["AIConfig", "PROVIDERS", "Turn", "ai_config", "converse", "parse_json"]


@dataclass
class Turn:
    """One answer of the model."""

    text: str = ""
    calls: List[Dict[str, Any]] = field(default_factory=list)
    raw: Any = None
    usage: Dict[str, Any] = field(default_factory=dict)
    refused: bool = False

    def as_history(self, provider: str) -> Dict[str, Any]:
        """The answer as a history item."""
        return {"role": "assistant", "text": self.text, "calls": self.calls, "provider": provider, "raw": self.raw}


async def converse(cfg: AIConfig, system: str, messages: List[Dict[str, Any]],
                   tools: Optional[List[Dict[str, Any]]] = None, want_json: bool = False,
                   transport: Any = None) -> Turn:
    """
    Send the history to the person's AI and return its answer.

    @pattern Strategy / Adapter
    @governedBy AGENTS.md#segurança
    @preExecution ``cfg`` from ``ai_config``; ``messages`` in the neutral format above.
    @postExecution ``Turn``; ``PilotError`` (``AI_*``) when the service refuses or does not answer.
    """
    family = cfg.provider.family
    if family == "claude":
        from webpilot_core.ai import claude
        return await claude.converse(cfg, system, messages, tools, want_json, transport)
    if family == "openai":
        from webpilot_core.ai import openai_compat
        return await openai_compat.converse(cfg, system, messages, tools, want_json, transport)
    from webpilot_core.ai import google
    return await google.converse(cfg, system, messages, tools, want_json, transport)


def parse_json(text: str) -> Any:
    """The JSON object in a model answer (tolerates text or a code fence around it)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("sem JSON")
    return json.loads(text[start:end + 1])
