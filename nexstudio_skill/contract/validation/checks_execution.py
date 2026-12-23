# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/checks_execution.py - Execution conformance and acceptance scenarios.

The host runs every acceptance scenario of the manifest once; the execution checks look at how the plugin behaved in
those runs (accepted fast, valid states, ordered events, structured errors, cancellation, heartbeats) and each scenario
becomes one ``acceptance.<id>`` check.
"""
from typing import Any, Dict, List, Set

from pydantic import ValidationError

from ..execution import ACCEPT_DEADLINE_SECONDS, ExecutionError, ExecutionEvent, can_transition
from ..manifest import AcceptanceScenario, Manifest
from ..tools import ValidateResult, tool_name
from .protocols import ConformanceHost, ConformanceRun, PluginClient
from .report import CheckResult, failed, from_problems, passed

INVALID_ARTIFACT: Dict[str, Any] = {"__nexstudio_invalid__": True}


def contains(actual: Any, expected: Any) -> bool:
    """True when ``expected`` is a recursive subset of ``actual`` (dict keys; lists and scalars compared whole)."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and contains(actual[k], v) for k, v in expected.items())
    return actual == expected


async def _validate_rejects(manifest: Manifest, client: PluginClient) -> CheckResult:
    name = tool_name(manifest.mcp.domain, "validate")
    problems = []
    for artifact in manifest.artifact_types:
        outcome = await client.call_tool(name, {"artifact_type": artifact.type, "artifact": INVALID_ARTIFACT})
        if not outcome.ok:
            problems.append(f"'{artifact.type}': '{name}' falhou em vez de responder ({outcome.error})")
            continue
        try:
            result = ValidateResult.model_validate(outcome.structured or {})
        except ValidationError as err:
            problems.append(f"'{artifact.type}': resposta fora do contrato ({err.errors()[0]['msg']})")
            continue
        if result.valid or not result.errors:
            problems.append(f"'{artifact.type}': aceitou um artefato inválido")
    return from_problems("exec.validate_rejects_invalid", problems,
                         "Valide o artefato contra o esquema e devolva cada problema com 'path' e 'fix'.")


def _run_problems(scenario: AcceptanceScenario, run: ConformanceRun) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {"accept": [], "states": [], "events": [], "heartbeat": []}
    sid = scenario.id
    if not run.accepted:
        out["accept"].append(f"'{sid}': execução não aceita ({run.accept_error})")
    elif run.accept_seconds >= ACCEPT_DEADLINE_SECONDS:
        out["accept"].append(f"'{sid}': aceitou em {run.accept_seconds:.1f}s (máximo {ACCEPT_DEADLINE_SECONDS:.0f}s)")
    chain = run.transitions
    if not chain or chain[0] != "queued":
        out["states"].append(f"'{sid}': não começou em 'queued'")
    for a, b in zip(chain, chain[1:]):
        if not can_transition(a, b):
            out["states"].append(f"'{sid}': passagem inválida {a} -> {b}")
    if run.status is None:
        out["states"].append(f"'{sid}': não terminou no tempo limite")
    seqs = []
    for raw in run.events:
        try:
            seqs.append(ExecutionEvent.model_validate(raw).seq)
        except ValidationError as err:
            out["events"].append(f"'{sid}': evento fora do contrato ({err.errors()[0]['msg']})")
    if seqs != list(range(1, len(seqs) + 1)):
        out["events"].append(f"'{sid}': sequência {seqs[:10]} não é 1, 2, 3...")
    out["events"] += [f"'{sid}': chamada recusada: {reason}" for reason in run.rejected_calls]
    if "running" in chain and run.heartbeat_count < 1:
        out["heartbeat"].append(f"'{sid}': nenhum sinal de vida durante a execução")
    return out


def _acceptance(scenario: AcceptanceScenario, run: ConformanceRun) -> CheckResult:
    expect = scenario.expect
    problems = []
    if run.status != expect.status:
        problems.append(f"terminou em {run.status!r}, esperado {expect.status!r}")
    if expect.error_code and (run.error or {}).get("code") != expect.error_code:
        problems.append(f"código de erro {(run.error or {}).get('code')!r}, esperado {expect.error_code!r}")
    if expect.result_contains and not contains(run.result or {}, expect.result_contains):
        problems.append("o resultado não contém o esperado")
    seen: Set[str] = {str(e.get("type")) for e in run.events}
    missing = [t for t in expect.event_types if t not in seen]
    if missing:
        problems.append(f"faltaram eventos: {', '.join(missing)}")
    check_id = f"acceptance.{scenario.id}"
    if not problems:
        return passed(check_id, f"terminou em {run.status}")
    return failed(check_id, "; ".join(problems), "Ajuste o plugin (ou o cenário) para o comportamento declarado.")


async def check_execution(manifest: Manifest, client: PluginClient, host: ConformanceHost) -> List[CheckResult]:
    """
    Run every acceptance scenario and check the execution behaviour.

    @pattern Specification
    @governedBy docs/skills/PLANO.md#43-execução
    @preExecution Valid manifest with the required tools present.
    @postExecution Fixed ``exec.*`` checks followed by one ``acceptance.<id>`` per scenario.
    """
    checks = [await _validate_rejects(manifest, client)]
    runs: List[tuple] = []
    for scenario in manifest.acceptance:
        artifact = manifest.artifact_type(scenario.artifact_type)
        timeout = float(artifact.execution.max_duration_seconds if artifact else 60) + 10.0
        run = await host.run(scenario.artifact_type, scenario.artifact, scenario.input,
                             cancel_after_seconds=scenario.cancel_after_seconds, timeout_seconds=min(timeout, 120.0))
        runs.append((scenario, run))

    merged: Dict[str, List[str]] = {"accept": [], "states": [], "events": [], "heartbeat": []}
    for scenario, run in runs:
        for key, items in _run_problems(scenario, run).items():
            merged[key] += items
    failures = []
    for scenario, run in runs:
        if run.status == "failed":
            try:
                ExecutionError.model_validate(run.error or {})
            except ValidationError:
                failures.append(f"'{scenario.id}': erro sem code, what, why e fix")
    cancels = [(s, r) for s, r in runs if s.expect.status == "cancelled"]
    cancel_problems = [f"'{s.id}': terminou em {r.status!r} depois do pedido de cancelamento"
                       for s, r in cancels if r.status != "cancelled"]

    checks += [
        from_problems("exec.accepts_fast", merged["accept"],
                      "Responda a 'execute' na hora com {accepted: true} e faça o trabalho em segundo plano."),
        from_problems("exec.states_valid", merged["states"],
                      "Termine toda execução com 'finish' (succeeded, failed ou cancelled) dentro do prazo."),
        from_problems("exec.events_ordered", merged["events"],
                      "Envie eventos no formato do contrato, numerados a partir de 1, sem pular."),
        from_problems("exec.failure_formatted", failures, "Em falha, envie 'error' com code, what, why e fix."),
        from_problems("exec.cancel_works", cancel_problems,
                      "Ao receber 'cancel', pare o trabalho e termine com 'cancelled'.",
                      "nenhum tipo cancelável" if not cancels else ""),
        from_problems("exec.heartbeat", merged["heartbeat"],
                      "Envie um sinal de vida ao começar e depois a cada 'heartbeat_seconds' (o SDK faz isso)."),
    ]
    checks += [_acceptance(scenario, run) for scenario, run in runs]
    return checks
