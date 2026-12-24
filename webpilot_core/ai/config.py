# -*- coding: utf-8 -*-
"""
webpilot_core/ai/config.py - Where the plugin asks for AI: the model nexStudio already has configured (contract 1.5).

The manifest declares ``platform_model``; nexStudio sends ``X-Model-Url`` and ``X-Model-Token`` on the tool calls made
for a person (screen and Coach: 5 minutes, up to 40 model calls), on executions (the whole run, up to 200) and on the
Studio panel requests of the hosted plugin. A routine may pick the model (``options.ai_model``, one of ``MODELS``). The plugin has no AI key of its own and never uses another AI in its place:
without the token the AI functions stop with an actionable error.
"""
from dataclasses import dataclass, field
from typing import Any, Dict

from webpilot_core.errors import PilotError


@dataclass(frozen=True)
class AIConfig:
    """Address and token of nexStudio's model endpoint for this call."""

    url: str
    token: str = field(repr=False)
    model: str = ""  # empty: the platform's default model


# Gemini models a routine may pick (the nexStudio catalog); "" = the model nexStudio has as default.
MODELS: Dict[str, str] = {
    "": "Padrão do nexStudio",
    "gemini-3.8-flash": "Gemini 3.8 Flash",
    "gemini-3.5-flash": "Gemini 3.5 Flash",
    "gemini-3.5-pro": "Gemini 3.5 Pro",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen",
}


@dataclass(frozen=True)
class ModelChoice:
    """nexStudio's model endpoint of ``call`` with the model the routine picked (``options.ai_model``)."""

    call: Any = field(repr=False)
    ai_model: str = ""

    @property
    def model_url(self) -> str:
        return str(getattr(self.call, "model_url", "") or "")

    @property
    def model_token(self) -> str:
        return str(getattr(self.call, "model_token", "") or "")


def choose(call: Any, ai_model: Any) -> ModelChoice:
    """
    ``call`` (a tool call, a panel request) asking for the routine's model.

    @pattern Value Object
    @governedBy docs/overview.md
    @preExecution ``ai_model`` comes from ``options.ai_model`` (the schema only accepts keys of ``MODELS``).
    @postExecution ``PilotError`` ``AI_MODEL_UNKNOWN`` for a model outside ``MODELS`` (never a silent swap).
    """
    model = str(ai_model or "").strip()
    if model not in MODELS:
        raise PilotError("AI_MODEL_UNKNOWN", f"O modelo de IA '{model}' não está na lista.",
                         "A rotina pede um modelo que o Web Pilot não oferece.",
                         "Escolha um modelo da lista Modelo de IA no editor (ou Padrão do nexStudio).")
    return ModelChoice(call, model)


def ai_config(call: Any) -> AIConfig:
    """
    The model endpoint of the current call.

    @pattern Value Object
    @governedBy AGENTS.md#segurança
    @preExecution ``call`` has ``model_url`` and ``model_token`` (``current_call()``, a studio session or a test).
    @postExecution ``AIConfig``; ``PilotError`` ``AI_NOT_AVAILABLE`` when nexStudio did not send them.
    """
    if isinstance(call, AIConfig) and call.url and call.token:
        return call
    url = str(getattr(call, "model_url", "") or "").strip()
    token = str(getattr(call, "model_token", "") or "").strip()
    if not url or not token:
        raise not_available()
    return AIConfig(url, token, str(getattr(call, "ai_model", "") or ""))


class CurrentCall:
    """The model endpoint of the nexStudio tool call running now (empty outside one: panels bring their own)."""

    @staticmethod
    def _call() -> Any:
        from nexstudio_skill.auth import current_call
        try:
            return current_call()
        except RuntimeError:
            return None

    @property
    def model_url(self) -> str:
        return str(getattr(self._call(), "model_url", "") or "")

    @property
    def model_token(self) -> str:
        return str(getattr(self._call(), "model_token", "") or "")


def not_available() -> PilotError:
    return PilotError("AI_NOT_AVAILABLE", "A IA do nexStudio não está disponível aqui.",
                      "A habilidade usa a IA configurada no nexStudio, que não veio neste pedido (o nexStudio só a "
                      "envia com a versão que já tem IA da plataforma; o painel do Estúdio só a recebe com a "
                      "habilidade instalada do GitHub).",
                      "Peça ao administrador para atualizar o nexStudio e a habilidade e configurar a IA em Sistema; "
                      "enquanto isso, use a função pelo Coach.")


def by_status(status: int, detail: str) -> PilotError:
    """nexStudio's refusal of a model call, with what to do."""
    why = detail[:300] or f"O nexStudio respondeu {status}."
    if status == 401:
        return PilotError("AI_TOKEN_EXPIRED", "A autorização de IA desta ação venceu.", why,
                          "Repita a ação: cada ação nova traz uma autorização nova (vale 5 minutos).")
    if status == 403:
        return PilotError("AI_NOT_ENABLED", "O nexStudio não liberou a IA para esta habilidade.", why,
                          "Peça ao administrador para ativar e atualizar a habilidade (ela declara a IA da plataforma).")
    if status == 429:
        return PilotError("AI_RATE_LIMITED", "Esta ação já usou o limite de chamadas de IA.", why,
                          "Repita a ação para ter um limite novo, ou peça algo menor de cada vez.")
    if status == 413:
        return PilotError("AI_TOO_BIG", "A conversa ficou grande demais para a IA.", why,
                          "Comece uma conversa nova ou peça com menos páginas de uma vez.")
    return unavailable(why)


def unavailable(why: str) -> PilotError:
    return PilotError("AI_UNAVAILABLE", "A IA do nexStudio não respondeu.", why[:300],
                      "Tente de novo em instantes; se continuar, avise o administrador (IA em Sistema).")
