# -*- coding: utf-8 -*-
"""
webpilot_core/templating.py - ``{{params.x}}``, ``{{vars.x}}`` and ``{{secrets.X}}`` placeholders in step values.

No expressions, no code: a placeholder is replaced by the value, nothing else. Secrets are the person's own site
login (``user_secrets``) and are never written to events, logs or the result.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Tuple

from webpilot_core.errors import PilotError

TOKEN_RE = re.compile(r"\{\{\s*(params|vars|secrets)\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
ANY_BRACES_RE = re.compile(r"\{\{(.*?)\}\}")
SECRET_NAMES = ("SITE_USER", "SITE_PASSWORD")


def references(text: str) -> List[Tuple[str, str]]:
    """Every ``(root, name)`` placeholder in ``text``."""
    return [(m.group(1), m.group(2)) for m in TOKEN_RE.finditer(text or "")]


def malformed(text: str) -> List[str]:
    """Placeholders written with ``{{ }}`` that are not ``params``, ``vars`` or ``secrets``."""
    return [m.group(0) for m in ANY_BRACES_RE.finditer(text or "") if not TOKEN_RE.fullmatch(m.group(0))]


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(_as_text(v) for v in value if not isinstance(v, dict))
    if isinstance(value, dict):
        return ""
    return str(value)


@dataclass
class Scope:
    """Values available to placeholders during one run."""

    params: Dict[str, str] = field(default_factory=dict)
    vars: Dict[str, Any] = field(default_factory=dict)
    secret: Callable[[str], str] = lambda _name: ""

    def render(self, text: str) -> str:
        """Replace every placeholder; an unknown variable or a missing secret is an error, never an empty guess."""
        def value(match: "re.Match[str]") -> str:
            root, name = match.group(1), match.group(2)
            if root == "params":
                return self.params.get(name, "")
            if root == "vars":
                if name not in self.vars:
                    raise PilotError("UNKNOWN_VARIABLE", f"A variável '{name}' ainda não foi coletada.",
                                     "Um passo usa {{vars." + name + "}} antes de algum passo guardar esse nome.",
                                     "Ponha o passo que extrai e guarda essa variável antes deste.")
                return _as_text(self.vars[name])
            secret = (self.secret(name) or "").strip()
            if not secret:
                raise PilotError("SECRET_MISSING", f"Falta o seu acesso '{name}' para esta rotina.",
                                 "A rotina usa o seu login do site, mas a chave não foi cadastrada.",
                                 "Cadastre o usuário e a senha do site no botão Minha Chave da habilidade.")
            return secret
        return TOKEN_RE.sub(value, text or "")

    def uses_secret(self, text: str) -> bool:
        """True when ``text`` has a secret placeholder (its rendered value must never be shown)."""
        return any(root == "secrets" for root, _ in references(text))
