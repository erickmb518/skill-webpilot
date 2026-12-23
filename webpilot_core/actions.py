# -*- coding: utf-8 -*-
"""
webpilot_core/actions.py - Catalog of the step actions of a routine: required fields and which engine runs each.

Steps are declarative (no code): the catalog is the single source for the validator, the runner, the AI suggestion
and the documentation tables.
"""
import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
ATTRIBUTE_RE = re.compile(r"^[A-Za-z_:][A-Za-z0-9_:.-]{0,63}$")
FIELD_RE = re.compile(r"^\s*([a-z][a-z0-9_]{0,31})\s*=\s*(.*?)\s*$")
MAX_PAGES = 50
MAX_WAIT_MS = 600_000


@dataclass(frozen=True)
class ActionSpec:
    """What a step action needs and where it runs."""

    label: str
    required: Tuple[str, ...]
    browser_only: bool
    description: str


ACTIONS: Dict[str, ActionSpec] = {
    "goto": ActionSpec("Abrir Página", ("url",), False, "Abre um endereço (aceita {{params.*}})."),
    "click": ActionSpec("Clicar", ("selector",), True, "Clica no elemento."),
    "fill": ActionSpec("Preencher", ("selector", "value"), True, "Escreve o valor num campo."),
    "select": ActionSpec("Escolher Opção", ("selector", "value"), True, "Escolhe uma opção de lista (valor ou texto)."),
    "press": ActionSpec("Apertar Tecla", ("key",), True, "Aperta uma tecla (Enter, Tab...), num campo ou na página."),
    "wait_for": ActionSpec("Esperar Elemento", ("selector",), True, "Espera o elemento aparecer ou sumir."),
    "wait": ActionSpec("Aguardar", ("ms",), False, "Espera um tempo fixo, em milissegundos."),
    "scroll": ActionSpec("Rolar Página", (), True, "Rola a página para baixo (ou para cima, com valor negativo)."),
    "extract_text": ActionSpec("Extrair Texto", ("selector", "save_as"), False, "Guarda o texto do elemento."),
    "extract_attribute": ActionSpec("Extrair Atributo", ("selector", "attribute", "save_as"), False,
                                    "Guarda um atributo do elemento (href, src, value...)."),
    "extract_table": ActionSpec("Extrair Tabela", ("save_as",), False, "Guarda uma tabela como linhas."),
    "extract_list": ActionSpec("Extrair Lista", ("selector", "fields", "save_as"), False,
                               "Guarda um bloco que se repete como linhas, seguindo a paginação se pedido."),
    "solve_captcha": ActionSpec("Resolver Captcha", ("selector", "save_as"), True,
                                "Lê o texto da imagem de captcha (seletor da imagem) pelo serviço escolhido em 'service' "
                                "e guarda numa variável, para usar em Preencher com {{vars.nome}}."),
    "screenshot": ActionSpec("Capturar Tela", (), True, "Grava uma imagem da página."),
    "download": ActionSpec("Baixar Arquivo", ("selector",), False, "Baixa o arquivo do link ou botão."),
    "assert": ActionSpec("Conferir Página", (), False, "Para a rotina se o elemento ou o texto não estiver na página."),
}

STATES = ("visible", "hidden", "attached")


def parse_field(line: str) -> Optional[Tuple[str, str, str]]:
    """
    Parse one field of ``extract_list``: ``nome = seletor`` or ``nome = seletor @atributo`` (``nome = @href`` reads
    the attribute of the repeated block itself). Returns ``(name, selector, attribute)`` or ``None`` when malformed.
    """
    match = FIELD_RE.match(line or "")
    if not match:
        return None
    name, rest = match.group(1), match.group(2)
    selector, attribute = rest, ""
    if rest.startswith("@"):
        selector, attribute = "", rest[1:].strip()
    elif " @" in rest:
        selector, attribute = (part.strip() for part in rest.rsplit(" @", 1))
    if attribute and not ATTRIBUTE_RE.match(attribute):
        return None
    return name, selector, attribute
