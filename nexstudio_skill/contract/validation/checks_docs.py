# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/checks_docs.py - Checks of the documentation the plugin must serve.
"""
import re
from typing import Dict, List, Optional

from ..execution import ERROR_CODE_PATTERN
from ..manifest import Manifest
from ..tools import ToolInfo
from .protocols import PluginClient
from .report import CheckResult, failed, from_problems, skipped

MIN_DOC_CHARS = 200
_FIX_MARKERS = ("como corrigir", "how to fix")
_HEADING_RE = re.compile(r"^#{2,4}\s+`?([A-Z][A-Z0-9_]{2,63})`?\s*$", re.MULTILINE)


def _error_sections(text: str) -> Dict[str, str]:
    sections: Dict[str, str] = {}
    matches = list(_HEADING_RE.finditer(text))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        code = match.group(1)
        if re.match(ERROR_CODE_PATTERN, code):
            sections[code] = text[match.end():end]
    return sections


async def check_docs(manifest: Manifest, tools: Optional[List[ToolInfo]], client: PluginClient) -> List[CheckResult]:
    """
    Fetch and check the plugin documentation.

    @pattern Specification
    @governedBy docs/skills/PLANO.md#45-validação-compartilhada
    @preExecution Valid manifest; ``tools`` is None when the tool listing failed.
    @postExecution One result per fixed ``docs.*`` check.
    """
    texts: Dict[str, Optional[str]] = {}
    for key, path in manifest.docs.model_dump().items():
        try:
            texts[key] = await client.fetch_doc(path)
        except Exception:  # noqa: BLE001 - any fetch failure is a missing document for the report
            texts[key] = None

    missing = []
    for key, path in manifest.docs.model_dump().items():
        text = texts.get(key)
        if text is None:
            missing.append(f"{key} ({path}) não foi encontrado")
        elif len(text.strip()) < MIN_DOC_CHARS:
            missing.append(f"{key} ({path}) tem menos de {MIN_DOC_CHARS} caracteres")
    checks = [from_problems("docs.present", missing,
                            "Sirva cada documento declarado em 'docs' (Markdown), com conteúdo de verdade.")]

    manual = texts.get("mcp_manual") or ""
    if tools is None:
        checks.append(skipped("docs.tools_covered", "a lista de ferramentas não pôde ser lida"))
    else:
        uncovered = [f"'{t.name}' não aparece no manual" for t in tools if t.name not in manual]
        checks.append(from_problems("docs.tools_covered", uncovered,
                                    "Descreva no manual do MCP cada ferramenta, pelo nome exato."))

    errors_text = texts.get("errors")
    if errors_text is None:
        checks.append(skipped("docs.errors_have_fix", "o documento de erros não foi encontrado"))
    else:
        sections = _error_sections(errors_text)
        if not sections:
            checks.append(failed("docs.errors_have_fix", "nenhum código de erro em título ('## CODIGO_DO_ERRO')",
                                 "Liste cada código de erro como título, com 'Como corrigir:' na seção."))
        else:
            no_fix = [f"'{code}' sem 'Como corrigir'" for code, body in sections.items()
                      if not any(marker in body.lower() for marker in _FIX_MARKERS)]
            checks.append(from_problems("docs.errors_have_fix", no_fix,
                                        "Escreva 'Como corrigir:' em cada código de erro."))

    changelog = texts.get("changelog")
    if changelog is None:
        checks.append(skipped("docs.changelog_has_version", "o histórico de versões não foi encontrado"))
    elif manifest.version in changelog:
        checks.append(from_problems("docs.changelog_has_version", [], ""))
    else:
        checks.append(failed("docs.changelog_has_version",
                             f"a versão {manifest.version} não aparece no histórico",
                             "Acrescente ao histórico de versões o que mudou nesta versão."))
    return checks
