# -*- coding: utf-8 -*-
"""
webpilot_core/runner.py - Runs a whole routine for one execution: parameters, start page, steps, result and files.

Each step is one ``step_started``/``step_finished`` pair in the execution history. Cancellation is checked between
steps and inside waits and pagination. An optional step that fails is logged and skipped; any other failure stops the
run with the step number in the message (and a screenshot ``erro.png`` on the browser, when enabled).
"""
import time
from typing import Any, Callable, Dict, List, Optional

from nexstudio_skill import Run, SkillFailure

from webpilot_core import captcha
from webpilot_core.ai import choose
from webpilot_core.routine_settings import with_routine
from webpilot_core.actions import ACTIONS
from webpilot_core.engines import Engine, FileOut, make_engine
from webpilot_core.errors import PilotError
from webpilot_core.proxy import proxy_from
from webpilot_core.result import build_result, data_files
from webpilot_core.step_actions import StepEnv, run_step
from webpilot_core.templating import Scope
from webpilot_core.validation import validate_routine

DEFAULT_TIMEOUT_MS = 15_000
EngineFactory = Callable[[str, Dict[str, Any]], Engine]


def failure(exc: PilotError, prefix: str = "") -> SkillFailure:
    """``PilotError`` as the structured failure of the run."""
    return SkillFailure(exc.code, f"{prefix}{exc.what}"[:500], exc.why, exc.fix)


def resolve_params(artifact: Dict[str, Any], given: List[Dict[str, Any]]) -> Dict[str, str]:
    """Input pairs as a dict; a required parameter without value stops the run before any page opens."""
    values = {str(p.get("name") or ""): str(p.get("value") if p.get("value") is not None else "")
              for p in given or []}
    out: Dict[str, str] = {}
    for param in artifact.get("params") or []:
        name = param["name"]
        value = values.get(name, "").strip()
        if not value and param.get("required"):
            label = param.get("label") or name
            raise PilotError("PARAM_REQUIRED", f"Falta o parâmetro '{label}'.",
                             f"A rotina declara '{name}' como obrigatório e a execução chegou sem valor.",
                             f"Informe '{name}' na entrada da execução (ex.: {param.get('example') or 'um valor'}).")
        out[name] = value
    return out


def unknown_params(artifact: Dict[str, Any], given: List[Dict[str, Any]]) -> List[str]:
    """Names sent in the input that the routine does not declare (usually a typo)."""
    declared = {str(p.get("name")) for p in artifact.get("params") or []}
    return sorted({str(p.get("name") or "") for p in given or []} - declared - {""})


async def _flush_notes(run: Run, engine: Engine) -> None:
    """Warnings of the engine (page cut at the size limit, pagination that stopped) go to the history."""
    notes = getattr(engine, "notes", None)
    while notes:
        await run.log(notes.pop(0), level="warning")


def _refuse_extension_routine(options: Dict[str, Any]) -> None:
    """A routine marked to run in the person's browser never opens a page on the server."""
    if options.get("run_on") == "browser_extension":
        raise PilotError("RUNS_IN_EXTENSION", "Esta rotina usa a sessão da pessoa e roda pela extensão Navegação "
                         "Auxiliada.", "Em Onde Roda ela está como Navegador da Pessoa: o servidor do Web Pilot não "
                         "tem os logins dela.", "Rode a rotina pela extensão Navegação Auxiliada, no navegador da "
                         "pessoa, ou mude Onde Roda para Servidor se o site abrir sem a sessão dela.")


def _ensure_valid(artifact: Dict[str, Any]) -> None:
    errors = [i for i in validate_routine(artifact) if i.severity == "error"]
    if errors:
        first = errors[0]
        raise PilotError("INVALID_ROUTINE", f"A rotina tem {len(errors)} problema(s); o primeiro em "
                         f"'{first.path}': {first.message}.", "A rotina não passou na validação.", first.fix)
    if not artifact.get("steps"):
        raise PilotError("INVALID_ROUTINE", "A rotina não tem passos.", "Não há nada a executar.",
                         "Acrescente ao menos um passo à rotina.")


async def execute_routine(run: Run, engine_factory: Optional[EngineFactory] = None) -> Dict[str, Any]:
    """
    Execute the routine of ``run.artifact`` with ``run.input``.

    @pattern Template Method
    @governedBy docs/skills/EXECUCAO.md
    @preExecution ``run`` comes from the SDK (or a test double with the same methods).
    @postExecution Result dict (``result_schema`` of ``routine``) and data files; ``SkillFailure`` on failure,
    ``Cancelled`` when nexStudio stops the run.
    """
    artifact, started = run.artifact, time.monotonic()
    options = artifact.get("options") or {}
    timeout_ms = int(options.get("timeout_ms") or DEFAULT_TIMEOUT_MS)
    engine_kind = artifact.get("engine") or "http"
    try:
        _refuse_extension_routine(options)
        _ensure_valid(artifact)
        given = (run.input or {}).get("params") or []
        scope = Scope(params=resolve_params(artifact, given))
        ai = choose(run.call, options.get("ai_model"))
        secret = with_routine(options, run.call.secret)  # captcha and proxy: routine's settings + the person's secrets
        proxy = await proxy_from(secret)
    except PilotError as exc:
        raise failure(exc) from None
    ignored = unknown_params(artifact, given)
    if ignored:
        await run.log(f"Parâmetros ignorados (a rotina não declara): {', '.join(ignored)}. Confira os nomes.",
                      level="warning")

    async def save(out: FileOut) -> None:
        await run.save_file(out.filename, out.data, out.mime_type)

    async def solver(image: bytes, service: str) -> Dict[str, str]:
        return await captcha.solve(image, service, secret, sleep=run.sleep, model=ai)

    env = StepEnv(scope, save, run.sleep, run.check_cancelled, timeout_ms, solver)
    engine = engine_factory(engine_kind, options) if engine_factory else make_engine(engine_kind, options,
                                                                                    artifact.get("steps"), proxy)
    if proxy is not None:
        await run.log(f"Navegação pelo proxy da empresa ({proxy.label}).")
    log: List[Dict[str, Any]] = []
    order: List[str] = []
    try:
        async with run.step("abrir", "Abrir navegador" if engine_kind == "browser" else "Preparar coleta"):
            await engine.open()
        start = str(artifact.get("start_url") or "").strip()
        if start:
            async with run.step("inicio", "Abrir endereço inicial"):
                await engine.goto(scope.render(start), timeout_ms)
            await _flush_notes(run, engine)
        for i, step in enumerate(artifact["steps"]):
            run.check_cancelled()
            await _one_step(run, engine, step, i, env, log, order, options)
            await _flush_notes(run, engine)
        variables = dict(scope.vars)
        async with run.step("arquivos", "Gravar dados coletados"):
            for out in data_files(variables):
                await save(out)
        return build_result(variables=variables, order=order, rows_from=str(options.get("rows_from") or ""),
                            pages_visited=engine.pages_visited, final_url=engine.url,
                            duration_ms=int((time.monotonic() - started) * 1000), steps=log)
    except PilotError as exc:
        raise failure(exc) from None
    finally:
        await engine.close()


async def _one_step(run: Run, engine: Engine, step: Dict[str, Any], i: int, env: StepEnv,
                    log: List[Dict[str, Any]], order: List[str], options: Dict[str, Any]) -> None:
    spec = ACTIONS[step["action"]]
    title = str(step.get("title") or spec.label)[:120]
    began = time.monotonic()
    entry = {"index": i + 1, "action": step["action"], "title": title, "status": "ok", "ms": 0, "detail": ""}
    try:
        async with run.step(f"passo-{i + 1}", f"{i + 1}. {title}"):
            entry["detail"] = (await run_step(engine, step, env)) or ""
    except PilotError as exc:
        entry.update(status="skipped" if step.get("optional") else "failed", detail=exc.what[:300])
        entry["ms"] = int((time.monotonic() - began) * 1000)
        log.append(entry)
        if step.get("optional"):
            await run.log(f"Passo {i + 1} ({title}) pulado: {exc.what}", level="warning")
            return
        await _error_screenshot(run, engine, options)
        raise PilotError(exc.code, f"Passo {i + 1} ({title}): {exc.what}", exc.why, exc.fix) from None
    entry["ms"] = int((time.monotonic() - began) * 1000)
    log.append(entry)
    if step.get("save_as"):
        order.append(str(step["save_as"]))


async def _error_screenshot(run: Run, engine: Engine, options: Dict[str, Any]) -> None:
    if not options.get("screenshot_on_error", True) or not hasattr(engine, "guard") or engine.pages_visited == 0:
        return
    try:
        await run.save_file("erro.png", await engine.screenshot(), "image/png")
    except Exception:  # noqa: BLE001 - the screenshot is a help, never the cause of the failure
        await run.log("Não foi possível capturar a tela do erro.", level="warning")
