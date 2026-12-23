# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/checks_connection.py - Checks that the plugin answers and refuses bad tokens.
"""
from typing import List

from pydantic import ValidationError

from ..manifest import Manifest
from ..tools import StatusResult, tool_name
from .protocols import PluginClient, TokenVariant
from .report import CheckResult, failed, passed
from ..version import is_compatible

_BAD_TOKENS = (
    ("conn.rejects_no_token", "none", "sem token"),
    ("conn.rejects_wrong_audience", "wrong_audience", "com token de outro plugin"),
    ("conn.rejects_expired", "expired", "com token vencido"),
    ("conn.rejects_tenant_mismatch", "tenant_mismatch", "com 'X-Tenant-Id' diferente da empresa do token"),
)


async def check_connection(manifest: Manifest, client: PluginClient) -> List[CheckResult]:
    """
    Call ``<domain>_status`` with a valid token and with each bad token.

    @pattern Specification
    @governedBy docs/skills/PLANO.md#6-segurança-e-tokens
    @preExecution Valid manifest.
    @postExecution One result per fixed ``conn.*`` check.
    """
    name = tool_name(manifest.mcp.domain, "status")
    checks: List[CheckResult] = []
    try:
        outcome = await client.call_tool(name, {})
    except Exception as exc:  # noqa: BLE001 - unreachable plugin is a report failure, not a crash
        checks.append(failed("conn.status_tool", f"o plugin não respondeu: {exc}",
                             "Confira o endereço registrado e se o serviço está no ar."))
    else:
        if not outcome.ok:
            checks.append(failed("conn.status_tool", f"'{name}' falhou: {outcome.error}",
                                 "Faça a ferramenta de situação responder com o token do nexStudio."))
        else:
            try:
                status = StatusResult.model_validate(outcome.structured or {})
            except ValidationError as err:
                checks.append(failed("conn.status_tool", f"resposta fora do contrato: {err.errors()[0]['msg']}",
                                     "Devolva {ok, version, contract_version}."))
            else:
                problems = []
                if not status.ok:
                    problems.append("o plugin diz que não está pronto (ok=false)")
                if status.version != manifest.version:
                    problems.append(f"versão {status.version} difere do manifesto ({manifest.version})")
                if not is_compatible(status.contract_version):
                    problems.append(f"contrato {status.contract_version} incompatível")
                checks.append(passed("conn.status_tool", f"versão {status.version}") if not problems else
                              failed("conn.status_tool", "; ".join(problems),
                                     "Alinhe a resposta de situação ao manifesto publicado."))

    for check_id, variant, label in _BAD_TOKENS:
        token: TokenVariant = variant  # type: ignore[assignment]
        try:
            bad = await client.call_tool(name, {}, token=token)
        except Exception as exc:  # noqa: BLE001
            checks.append(failed(check_id, f"chamada {label} quebrou a conexão: {exc}",
                                 "Recuse com erro de autenticação (401), sem derrubar a conexão."))
            continue
        if bad.auth_rejected:
            checks.append(passed(check_id, f"recusou a chamada {label}"))
        else:
            checks.append(failed(check_id, f"aceitou a chamada {label}",
                                 "Use o contexto do SDK, que confere assinatura, destinatário, validade e empresa."))
    return checks
