# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/runner.py - Run the whole validation of a plugin and build the report.

Order: manifest -> connection -> MCP -> docs -> screens -> execution and acceptance. A group that cannot run because
an earlier one failed is reported as skipped (never silently omitted), so the report always lists every check.
"""
from typing import List, Optional

from ..manifest import Manifest
from ..tools import ToolInfo, required_tool_names
from .checks_connection import check_connection
from .checks_docs import check_docs
from .checks_execution import check_execution
from .checks_manifest import check_manifest
from .checks_mcp import check_mcp
from .checks_screen import check_screens
from .protocols import ConformanceHost, PluginClient
from .report import CheckResult, Report, failed, skip_group, skipped


async def validate_plugin(client: PluginClient, host: Optional[ConformanceHost] = None) -> Report:
    """
    Validate a plugin end to end.

    @pattern Template Method
    @governedBy docs/skills/PLANO.md#45-validação-compartilhada
    @preExecution ``client`` reaches the plugin; ``host`` runs executions (None skips execution and acceptance).
    @postExecution Report with every fixed check (passed, failed or skipped) plus one per acceptance scenario.
    """
    checks: List[CheckResult] = []
    try:
        raw = await client.fetch_manifest()
    except Exception as exc:  # noqa: BLE001 - an unreachable manifest is a report failure
        checks.append(failed("manifest.schema", f"não foi possível ler o manifesto: {exc}",
                             "Sirva o manifesto em /.well-known/nexstudio-skill.json e confira o endereço."))
        checks += [skipped(i, "manifesto ilegível") for i in
                   ("manifest.contract_version", "manifest.labels", "manifest.acceptance_coverage")]
        raw = None
    manifest: Optional[Manifest] = None
    if raw is not None:
        manifest, manifest_checks = check_manifest(raw)
        checks += manifest_checks
    if manifest is None:
        for group in ("connection", "mcp", "docs", "screen", "execution"):
            checks += skip_group(group, "manifesto inválido")
        return Report(checks=checks)

    checks += await check_connection(manifest, client)

    tools: Optional[List[ToolInfo]] = None
    try:
        tools = await client.list_tools()
        instructions = await client.server_instructions()
    except Exception as exc:  # noqa: BLE001
        checks += [failed("mcp.required_tools", f"não foi possível listar as ferramentas: {exc}",
                          "Confira o caminho do MCP no manifesto e o token do nexStudio.")]
        checks += [skipped(i, "ferramentas não listadas") for i in (
            "mcp.names", "mcp.scope", "mcp.descriptions", "mcp.closed_schema",
            "mcp.no_identity_args", "mcp.instructions_refer_existing")]
    else:
        checks += check_mcp(manifest, tools, instructions)

    checks += await check_docs(manifest, tools, client)
    checks += check_screens(manifest, {t.name: t.scope for t in tools} if tools is not None else None)

    blocked = _execution_blocker(checks, tools, manifest)
    if host is None:
        checks += skip_group("execution", "validação sem execução (sem host de conformidade)")
    elif blocked:
        checks += skip_group("execution", blocked)
    else:
        checks += await check_execution(manifest, client, host)

    return Report(skill_id=manifest.id, plugin_version=manifest.version, checks=checks)


def _execution_blocker(checks: List[CheckResult], tools: Optional[List[ToolInfo]], manifest: Manifest) -> str:
    """Why executions cannot run yet ('' when they can)."""
    by_id = {c.id: c for c in checks}
    for check_id in ("manifest.contract_version", "conn.status_tool", "mcp.required_tools", "mcp.scope"):
        check = by_id.get(check_id)
        if check is not None and not check.ok:
            return f"'{check_id}' não passou"
    names = {t.name for t in tools or []}
    if not set(required_tool_names(manifest.mcp.domain)) <= names:
        return "faltam ferramentas obrigatórias"
    return ""
