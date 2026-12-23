# -*- coding: utf-8 -*-
"""
libs/skill_contract/common.py - Shared types of the skill plugin contract.

``LocalizedText`` is a map from language tag to text. ``pt-BR`` is always required (the nexStudio interface language
today); other languages are optional and used when the interface gains translations.
"""
import hashlib
import json
from typing import Annotated, Any, Dict

from pydantic import AfterValidator, BaseModel, ConfigDict

DEFAULT_LANGUAGE = "pt-BR"


def _check_localized(value: Dict[str, str]) -> Dict[str, str]:
    text = (value or {}).get(DEFAULT_LANGUAGE, "")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"o texto em '{DEFAULT_LANGUAGE}' é obrigatório")
    for lang, item in value.items():
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"o texto em '{lang}' está vazio")
    return value


LocalizedText = Annotated[Dict[str, str], AfterValidator(_check_localized)]


class ContractModel(BaseModel):
    """Base of every contract model: unknown fields are refused."""

    model_config = ConfigDict(extra="forbid")


def localized(value: Dict[str, str], language: str = DEFAULT_LANGUAGE) -> str:
    """Text in ``language``, falling back to ``pt-BR``."""
    return value.get(language) or value.get(DEFAULT_LANGUAGE, "")


def fingerprint(payload: Any) -> str:
    """
    Stable SHA-256 of a JSON payload (sorted keys), used to pin tool schemas and manifests.

    @pattern Value Object
    @governedBy docs/skills/PLANO.md#74-instalador-e-contrato-fixado
    @preExecution JSON-serialisable payload.
    @postExecution Same digest as ``agents/Ecossistema/servico.impressao`` for the same payload.
    """
    raw = json.dumps(payload or {}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def json_size(payload: Any) -> int:
    """Size in bytes of ``payload`` serialised as compact UTF-8 JSON."""
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
