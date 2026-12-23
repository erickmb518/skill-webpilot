# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/checks_mcp.py - Checks of the plugin MCP tools (static: listing only).
"""
import re
from typing import Any, Dict, List

from ..manifest import Manifest
from ..tools import (
    IDENTITY_ARGS, SCOPE_META_KEY, SCOPES, ToolInfo, name_problem, required_tool_names,
)
from .report import CheckResult, from_problems

_MIN_DESCRIPTION = 15


def _properties(schema: Dict[str, Any]) -> Dict[str, Any]:
    props = schema.get("properties")
    return props if isinstance(props, dict) else {}


def check_mcp(manifest: Manifest, tools: List[ToolInfo], instructions: str) -> List[CheckResult]:
    """
    Check the tools a plugin lists.

    @pattern Specification
    @governedBy docs/skills/PLANO.md#42-ferramentas-mcp-do-plugin
    @preExecution Valid manifest; tools listed with a valid call token.
    @postExecution One result per fixed ``mcp.*`` check.
    """
    domain = manifest.mcp.domain
    by_name = {t.name: t for t in tools}

    required = []
    for name, scope in required_tool_names(domain).items():
        tool = by_name.get(name)
        if tool is None:
            required.append(f"falta '{name}'")
        elif tool.scope != scope:
            required.append(f"'{name}' precisa declarar o alcance '{scope}' (declara {tool.scope!r})")

    for artifact in manifest.artifact_types:
        if artifact.trigger_tool is None:
            continue
        tool = by_name.get(artifact.trigger_tool)
        if tool is None:
            required.append(f"{artifact.type}: 'trigger_tool' {artifact.trigger_tool!r} não existe")
        elif tool.scope != "read":
            required.append(f"{artifact.type}: 'trigger_tool' {artifact.trigger_tool!r} precisa ser de leitura")

    names = [p for p in (name_problem(domain, t.name) for t in tools) if p]

    scopes = []
    for tool in tools:
        value = tool.meta.get(SCOPE_META_KEY)
        if value not in SCOPES:
            scopes.append(f"'{tool.name}': _meta['{SCOPE_META_KEY}'] = {value!r} (use read, draft ou production)")

    descriptions = []
    for tool in tools:
        if len((tool.description or "").strip()) < _MIN_DESCRIPTION:
            descriptions.append(f"'{tool.name}' sem descrição útil (mínimo {_MIN_DESCRIPTION} caracteres)")
        for arg, spec in _properties(tool.input_schema).items():
            if not isinstance(spec, dict) or not str(spec.get("description", "")).strip():
                descriptions.append(f"'{tool.name}.{arg}' sem descrição")

    closed = [f"'{t.name}'" for t in tools
              if t.input_schema.get("type") != "object" or t.input_schema.get("additionalProperties") is not False]

    identity = []
    for tool in tools:
        for arg in _properties(tool.input_schema):
            if arg.lower().replace("-", "_") in IDENTITY_ARGS:
                identity.append(f"'{tool.name}' recebe '{arg}'")

    mentioned = set(re.findall(rf"`({re.escape(domain)}_[a-z0-9_]+)`", instructions or ""))
    unknown = [f"as instruções citam '{name}', que não existe" for name in sorted(mentioned - set(by_name))]
    if not (instructions or "").strip():
        unknown.append("o servidor MCP não tem 'instructions' (manual curto para o Coach)")

    return [
        from_problems("mcp.required_tools", required,
                      f"Implemente {', '.join(required_tool_names(domain))} com o alcance do contrato.",
                      "status, validate, execute e cancel presentes"),
        from_problems("mcp.names", names, f"Renomeie para '{domain}_<acao>' em snake_case."),
        from_problems("mcp.scope", scopes, "Declare o alcance de cada ferramenta com @tool(scope=...) do SDK."),
        from_problems("mcp.descriptions", descriptions,
                      "Descreva cada ferramenta e cada parâmetro: é o que o Coach lê para decidir."),
        from_problems("mcp.closed_schema", [f"{c} aceita argumentos fora do esquema" for c in closed],
                      "Feche o esquema de entrada ('additionalProperties: false')."),
        from_problems("mcp.no_identity_args", identity,
                      "Tire o parâmetro: empresa, usuário e papel chegam no token assinado (contexto do SDK)."),
        from_problems("mcp.instructions_refer_existing", unknown,
                      "Escreva 'instructions' no servidor citando só ferramentas que existem, entre crases."),
    ]
