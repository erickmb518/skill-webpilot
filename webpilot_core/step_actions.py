# -*- coding: utf-8 -*-
"""
webpilot_core/step_actions.py - Runs one step of a routine on an engine.

``run_step`` returns a short detail for the step log; it never includes a value that came from a secret. Extraction
and page checks run in a worker thread: parsing and selecting on a big page take long enough to stall the heartbeats
and the other runs of the process.
"""
import asyncio
from typing import Any, Awaitable, Callable, Dict, List, Optional

from webpilot_core.actions import ACTIONS, parse_field
from webpilot_core.engines.base import Engine, FileOut
from webpilot_core.errors import PilotError
from webpilot_core.extract import (
    contains,
    extract_attribute,
    extract_list,
    extract_table,
    extract_text,
    page_text,
    select,
)
from webpilot_core.extract import MAX_ROWS
from webpilot_core.templating import Scope

SaveFile = Callable[[FileOut], Awaitable[None]]
Sleep = Callable[[float], Awaitable[None]]
Check = Callable[[], None]
Solver = Callable[[bytes, str], Awaitable[Dict[str, str]]]


async def _no_solver(_image: bytes, _service: str) -> Dict[str, str]:
    raise PilotError("CAPTCHA_NOT_CONFIGURED", "Resolver Captcha não está disponível aqui.",
                     "Esta execução não recebeu um serviço de captcha.", "Rode a rotina pelo nexStudio ou pelo Estúdio.")


class StepEnv:
    """What a step needs besides the engine: placeholders, file saving, cancellable wait and timing."""

    def __init__(self, scope: Scope, save_file: SaveFile, sleep: Sleep, check_cancelled: Check,
                 timeout_ms: int, solver: Optional[Solver] = None) -> None:
        self.scope = scope
        self.solver = solver or _no_solver
        self.save_file = save_file
        self.sleep = sleep
        self.check_cancelled = check_cancelled
        self.timeout_ms = timeout_ms


def _short(text: str, size: int = 80) -> str:
    return text if len(text) <= size else text[: size - 1] + "…"


async def _extract_list_pages(engine: Engine, step: Dict[str, Any], env: StepEnv, selector: str) -> List[Dict]:
    fields = [parsed for parsed in (parse_field(str(f)) for f in step.get("fields") or []) if parsed]
    next_selector = env.scope.render(str(step.get("next_selector") or ""))
    max_pages = int(step.get("max_pages") or 1)
    rows: List[Dict] = []
    for page in range(1, max_pages + 1):
        rows.extend(await asyncio.to_thread(extract_list, await engine.soup(), selector, fields, engine.url))
        if len(rows) >= MAX_ROWS or page == max_pages or not next_selector:
            break
        env.check_cancelled()
        if not await engine.follow(next_selector, env.timeout_ms, watch=selector):
            break
    return rows[:MAX_ROWS]


def _assert_check(soup: Any, selector: str) -> Optional[str]:
    """Text where the expected text is searched: the matched elements, the page, or ``None`` when nothing matched."""
    if not selector:
        return page_text(soup)
    found = select(soup, selector)
    return " ".join(el.get_text(" ", strip=True) for el in found) if found else None


async def _assert(engine: Engine, step: Dict[str, Any], env: StepEnv) -> str:
    selector = env.scope.render(str(step.get("selector") or ""))
    expected = env.scope.render(str(step.get("contains") or ""))
    message = str(step.get("value") or "").strip()
    where = await asyncio.to_thread(_assert_check, await engine.soup(), selector)
    if where is None:
        raise _assert_failed(message or f"o elemento '{_short(selector)}' não está na página")
    if expected and not contains(where, expected):
        raise _assert_failed(message or f"o texto '{_short(expected)}' não aparece na página")
    return "conferido"


def _assert_failed(reason: str) -> PilotError:
    return PilotError("ASSERTION_FAILED", f"A conferência da página falhou: {reason[:300]}.",
                      "A página aberta não é a esperada (login recusado, busca sem resultado, site mudou).",
                      "Abra a página no navegador e confira; ajuste o passo Conferir Página se o site mudou.")


async def run_step(engine: Engine, step: Dict[str, Any], env: StepEnv) -> Optional[str]:
    """
    Execute one step and return its log detail.

    @pattern Command
    @governedBy docs/overview.md
    @preExecution The routine passed ``validate_routine``; ``env.scope`` has params, vars and the secret reader.
    @postExecution Variables saved in ``env.scope.vars``; files saved through ``env.save_file``; ``PilotError`` on
    failure.
    """
    action = step["action"]
    render = env.scope.render
    timeout = int(step.get("timeout_ms") or env.timeout_ms)
    selector = render(str(step.get("selector") or ""))
    save_as = str(step.get("save_as") or "")
    multiple = bool(step.get("multiple"))
    if action == "goto":
        url = render(str(step["url"]))
        await engine.goto(url, timeout)
        return _short(engine.url)
    if action == "click":
        await engine.click(selector, timeout)
        return _short(selector)
    if action in ("fill", "select"):
        value = render(str(step.get("value") or ""))
        await (engine.fill if action == "fill" else engine.select)(selector, value, timeout)
        hidden = env.scope.hides(str(step.get("value") or ""))
        return f"{_short(selector)} = {'••••••' if hidden else _short(value, 40)}"
    if action == "press":
        await engine.press(str(step["key"]), selector or None, timeout)
        return str(step["key"])
    if action == "wait_for":
        await engine.wait_for(selector, str(step.get("state") or "visible"), timeout)
        return _short(selector)
    if action == "wait":
        await env.sleep(int(step["ms"]) / 1000)
        return f"{int(step['ms'])} ms"
    if action == "scroll":
        await engine.scroll(int(step.get("amount") or 800))
        return f"{int(step.get('amount') or 800)} px"
    if action == "extract_text":
        env.scope.vars[save_as] = await asyncio.to_thread(extract_text, await engine.soup(), selector, multiple)
        return _describe(save_as, env.scope.vars[save_as])
    if action == "extract_attribute":
        value = await asyncio.to_thread(extract_attribute, await engine.soup(), selector, str(step["attribute"]),
                                        multiple, engine.url)
        env.scope.vars[save_as] = value
        return _describe(save_as, value)
    if action == "extract_table":
        env.scope.vars[save_as] = await asyncio.to_thread(extract_table, await engine.soup(), selector or "table")
        return _describe(save_as, env.scope.vars[save_as])
    if action == "extract_list":
        env.scope.vars[save_as] = await _extract_list_pages(engine, step, env, selector)
        return _describe(save_as, env.scope.vars[save_as])
    if action == "solve_captcha":
        answer = await env.solver(await engine.element_image(selector, timeout), str(step.get("service") or "padrao"))
        env.scope.vars[save_as] = answer["text"]
        return f"{save_as}: {len(answer['text'])} caracteres ({answer['service']})"
    if action == "screenshot":
        name = render(str(step.get("filename") or "")) or "captura.png"
        await env.save_file(FileOut(_png_name(name), await engine.screenshot(), "image/png"))
        return _png_name(name)
    if action == "download":
        got = await engine.download(selector, timeout)
        custom = render(str(step.get("filename") or ""))
        out = FileOut(custom or got.filename, got.data, got.mime_type)
        await env.save_file(out)
        if save_as:
            env.scope.vars[save_as] = out.filename
        return f"{out.filename} ({len(out.data)} bytes)"
    if action == "assert":
        return await _assert(engine, step, env)
    raise PilotError("UNKNOWN_ACTION", f"Ação '{action}' desconhecida.", "O passo traz uma ação fora do catálogo.",
                     f"Use uma destas ações: {', '.join(ACTIONS)}.")


def _png_name(name: str) -> str:
    clean = name.replace("/", "_").replace("\\", "_")[:120]
    return clean if clean.lower().endswith(".png") else clean + ".png"


def _describe(name: str, value: Any) -> str:
    if isinstance(value, list):
        return f"{name}: {len(value)} itens"
    return f"{name}: {_short(str(value), 60)}"
