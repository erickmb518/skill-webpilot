# -*- coding: utf-8 -*-
"""
libs/skill_contract/ui_rules.py - Interface rules a skill plugin label must follow.

Mirror of ``.agents/rules/INTERFACE_GOVERNANCE.md``: at most two words in titles, buttons and badges, and no internal
technology names shown to the end user. Kept here (pure) so the plugin SDK enforces the same rules as the installer.
"""
import re
from typing import List, Tuple

MAX_LABEL_WORDS = 2

# Section 2 of INTERFACE_GOVERNANCE.md (compared case-insensitively, as whole words).
FORBIDDEN_TERMS: Tuple[str, ...] = (
    "postgres", "postgresql", "psycopg", "pgvector",
    "livekit", "webrtc", "sfu", "silero", "krisp",
    "antigravity", "adk", "genai", "whisper", "faster-whisper", "piper",
    "redis", "minio", "docker", "portainer", "swarm", "traefik", "k3s",
)

_WORD_RE = re.compile(r"[^\s]+")


def word_count(text: str) -> int:
    """Number of words separated by whitespace."""
    return len(_WORD_RE.findall(text or ""))


def forbidden_terms_in(text: str) -> List[str]:
    """
    Internal technology names found in ``text``.

    @pattern Policy
    @governedBy .agents/rules/INTERFACE_GOVERNANCE.md#2-proibição-estrita-de-nomes-de-tecnologias-internas-na-ui
    @preExecution Any text shown to the end user.
    @postExecution The forbidden terms present, lower-case, in the order of ``FORBIDDEN_TERMS``.
    """
    lowered = (text or "").lower()
    found = []
    for term in FORBIDDEN_TERMS:
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", lowered):
            found.append(term)
    return found


def label_problems(text: str, *, max_words: int = MAX_LABEL_WORDS) -> List[str]:
    """
    Problems of a short label (title, button, tab or badge), in Portuguese, ready for the validation report.

    @pattern Policy
    @governedBy .agents/rules/INTERFACE_GOVERNANCE.md#1-regra-de-limite-de-palavras-máximo-de-2-palavras
    @preExecution Label text in one language.
    @postExecution Empty list when the label is valid.
    """
    problems = []
    if not (text or "").strip():
        problems.append("rótulo vazio")
        return problems
    words = word_count(text)
    if words > max_words:
        problems.append(f"'{text}' tem {words} palavras (máximo {max_words})")
    terms = forbidden_terms_in(text)
    if terms:
        problems.append(f"'{text}' cita tecnologia interna ({', '.join(terms)})")
    return problems
