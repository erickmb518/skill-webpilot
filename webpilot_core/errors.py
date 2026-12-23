# -*- coding: utf-8 -*-
"""
webpilot_core/errors.py - Structured failure of the routine engine (what failed, why, how to fix).

Every expected failure is a ``PilotError`` with a code documented in ``docs/errors.md``. The executor turns it into
``SkillFailure``; the tools turn it into an answer with ``ok: false`` and a message for the person.
"""
from typing import Dict


class PilotError(Exception):
    """Expected failure of a routine, a page fetch or a browser action."""

    def __init__(self, code: str, what: str, why: str, fix: str) -> None:
        super().__init__(f"{code}: {what}")
        self.code = code
        self.what = what[:500]
        self.why = why[:1000]
        self.fix = fix[:1000]

    def as_answer(self) -> Dict[str, object]:
        """Answer of a tool that failed: never raises to the caller, always says how to fix."""
        return {"ok": False, "code": self.code, "message": f"{self.what} {self.fix}".strip()}


def selector_not_found(selector: str, why: str = "") -> PilotError:
    """The selector matched nothing on the current page."""
    return PilotError(
        "SELECTOR_NOT_FOUND",
        f"Nenhum elemento encontrado para o seletor '{selector[:120]}'.",
        why or "A página aberta não tem o elemento procurado, ou ele ainda não apareceu.",
        "Use Inspecionar para ver os seletores da página, confira o seletor do passo ou acrescente um passo "
        "Esperar Elemento antes dele.",
    )
