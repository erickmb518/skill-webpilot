# -*- coding: utf-8 -*-
"""
webpilot_core/templating.py - ``{{params.x}}`` and ``{{vars.x}}`` placeholders in step values.

No expressions, no code: a placeholder is replaced by the value, nothing else. The site login comes from the input
parameters like any other value; the old ``{{secrets.SITE_USER}}`` / ``{{secrets.SITE_PASSWORD}}`` are recognized only
to say how to change them.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from webpilot_core.errors import PilotError

TOKEN_RE = re.compile(r"\{\{\s*(params|vars|secrets)\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
ANY_BRACES_RE = re.compile(r"\{\{(.*?)\}\}")
HIDDEN_PARAM_RE = re.compile(r"senha|password|passwd|pass|token|secret|chave", re.I)


def login_keys_removed(name: str) -> PilotError:
    """Error for a step still using the removed site keys."""
    return PilotError("LOGIN_KEYS_REMOVED", f"O passo usa {{{{secrets.{name}}}}}, que não existe mais.",
                      "O login do site agora vem dos Parâmetros de Entrada da rotina.",
                      "Crie os parâmetros (ex.: usuario e senha) e troque {{secrets." + name + "}} por "
                      "{{params.usuario}} ou {{params.senha}} no passo; no Estúdio, preencha o campo de novo.")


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

    def render(self, text: str) -> str:
        """Replace every placeholder; an unknown variable is an error, never an empty guess."""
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
            raise login_keys_removed(name)
        return TOKEN_RE.sub(value, text or "")

    def hides(self, text: str) -> bool:
        """True when ``text`` uses a parameter named like a password (its value is not shown in the timeline)."""
        return any(root == "params" and HIDDEN_PARAM_RE.search(name) for root, name in references(text))
