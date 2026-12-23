# -*- coding: utf-8 -*-
"""
webpilot_core/ai/config.py - Which AI the person chose (provider, key, model) and the errors every provider shares.

The choice is the person's own (``user_secrets`` ``AI_PROVIDER``, optionally ``provider:model``, and ``AI_KEY``): the plugin has no AI
key of its own and never switches provider or model by itself. A missing or unknown choice is an error that says
what to fill in.
"""
from dataclasses import dataclass
from typing import Callable, Dict, Optional

from webpilot_core.errors import PilotError

PROVIDER_SECRET = "AI_PROVIDER"
KEY_SECRET = "AI_KEY"


@dataclass(frozen=True)
class Provider:
    """One AI service: display name, API family and the model used when the person names none."""

    id: str
    name: str
    family: str  # "claude", "openai" (chat completions) or "google" (generateContent)
    default_model: str
    endpoint: str = ""


PROVIDERS: Dict[str, Provider] = {
    "claude": Provider("claude", "Claude", "claude", "claude-opus-5-5"),
    "openai": Provider("openai", "ChatGPT", "openai", "gpt-5", "https://api.openai.com/v1/chat/completions"),
    "grok": Provider("grok", "Grok", "openai", "grok-4", "https://api.x.ai/v1/chat/completions"),
    "mistral": Provider("mistral", "Mistral", "openai", "mistral-large-latest",
                        "https://api.mistral.ai/v1/chat/completions"),
    "gemini": Provider("gemini", "Gemini", "google", "gemini-3.8-flash",
                       "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"),
    "vertex": Provider("vertex", "Vertex AI", "google", "gemini-3.8-flash",
                       "https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"),
}
ALIASES = {"anthropic": "claude", "chatgpt": "openai", "gpt": "openai", "xai": "grok", "google": "gemini",
           "vertex ai": "vertex", "vertexai": "vertex"}
CHOICES = "claude, openai (ChatGPT), grok, mistral, gemini ou vertex"


@dataclass(frozen=True)
class AIConfig:
    """The person's AI for this call."""

    provider: Provider
    key: str
    model: str


def _guess(key: str) -> Optional[str]:
    """Provider told by the key itself, when its prefix is unambiguous."""
    if key.startswith("sk-ant-"):
        return "claude"
    if key.startswith("xai-"):
        return "grok"
    if key.startswith("sk-"):
        return "openai"
    return None


def ai_config(secret: Callable[[str], str]) -> AIConfig:
    """
    Read the person's AI choice.

    @pattern Value Object
    @governedBy AGENTS.md#segurança
    @preExecution ``secret`` reads the caller's ``user_secrets`` (empty when absent).
    @postExecution ``AIConfig``; ``PilotError`` ``AI_NOT_CONFIGURED`` / ``AI_PROVIDER_UNKNOWN`` otherwise.
    """
    key = (secret(KEY_SECRET) or "").strip()
    if not key:
        raise PilotError("AI_NOT_CONFIGURED", "Falta a sua chave de IA.",
                         "As funções com IA usam a chave da pessoa que usa a habilidade, e ela não foi cadastrada.",
                         f"Cadastre Provedor de IA ({CHOICES}) e Chave de IA no botão Minha Chave da habilidade.")
    raw, _, chosen_model = (secret(PROVIDER_SECRET) or "").strip().partition(":")
    raw = raw.strip().lower()
    name = ALIASES.get(raw, raw) or _guess(key) or ""
    if name not in PROVIDERS:
        what = f"O provedor de IA '{raw[:40]}' não é conhecido." if raw else "Falta o Provedor de IA."
        raise PilotError("AI_PROVIDER_UNKNOWN", what, "Não dá para saber a que serviço a chave pertence.",
                         f"Preencha Provedor de IA com: {CHOICES} (para outro modelo: provedor:modelo).")
    provider = PROVIDERS[name]
    model = chosen_model.strip() or provider.default_model
    return AIConfig(provider, key, model)


def rejected(cfg: AIConfig) -> PilotError:
    return PilotError("AI_CREDENTIAL_REJECTED", f"A sua chave de IA foi recusada pelo {cfg.provider.name}.",
                      "O serviço não aceitou a chave cadastrada (inválida, vencida ou sem acesso ao modelo).",
                      "Confira a chave no painel do provedor e troque-a em Chave de IA no botão Minha Chave.")


def model_missing(cfg: AIConfig) -> PilotError:
    return PilotError("AI_MODEL_NOT_FOUND", f"O modelo '{cfg.model}' não existe no {cfg.provider.name} para a sua chave.",
                      "O serviço respondeu que não conhece esse modelo.",
                      "Escreva em Provedor de IA provedor:modelo com um modelo que a sua conta pode usar (veja a lista no painel do provedor).")


def rate_limited(cfg: AIConfig) -> PilotError:
    return PilotError("AI_RATE_LIMITED", f"O {cfg.provider.name} recusou por limite de uso.",
                      "A sua conta atingiu o limite de pedidos ou de saldo.", "Espere um pouco ou confira o saldo da conta.")


def unavailable(cfg: AIConfig, detail: str) -> PilotError:
    return PilotError("AI_UNAVAILABLE", f"O {cfg.provider.name} não atendeu o pedido.", detail[:300],
                      "Tente de novo em instantes.")


def by_status(cfg: AIConfig, status: int, detail: str) -> PilotError:
    """Shared error for an HTTP status from any provider."""
    if status in (401, 403):
        return rejected(cfg)
    if status == 404:
        return model_missing(cfg)
    if status == 429:
        return rate_limited(cfg)
    return unavailable(cfg, f"Erro {status}. {detail}")
