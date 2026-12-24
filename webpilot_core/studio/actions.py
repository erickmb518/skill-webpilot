# -*- coding: utf-8 -*-
"""
webpilot_core/studio/actions.py - What the panel and the Coach can do in a live studio, and how it becomes steps.

Both sides send the same ``StudioAction``. Interactions run on the open page and, when ``record`` is on, become routine
steps with a stable selector. A value equal to a parameter's example is recorded as ``{{params.*}}``
and a password is recorded only as a parameter. Extraction is tried on the current
page before it is added, so the person sees the rows the step will give.
"""
import asyncio
import functools
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, TypeVar

from pydantic import BaseModel, Field

from webpilot_core.actions import NAME_RE
from webpilot_core.errors import PilotError
from webpilot_core.safe_http import resolve_public_async
from webpilot_core.step_actions import StepEnv, run_step
from webpilot_core.studio import page_js
from webpilot_core.studio.session import StudioSession
from webpilot_core import captcha
from webpilot_core.ai import CurrentCall
from webpilot_core.studio.captcha_fill import fill_captcha
from webpilot_core.templating import Scope
from webpilot_core.validation import validate_routine

TIMEOUT_MS = 15_000
FRAME_QUALITY = 55
PREVIEW_ROWS = 10
EXTRACT_ACTIONS = ("extract_text", "extract_attribute", "extract_table", "extract_list", "assert", "solve_captcha")
SKIP_ON_REPLAY = ("screenshot", "download")
ValueFrom = Literal["typed", "param", "captcha"]
ActionName = Literal["click_at", "click", "fill", "select", "press", "scroll", "goto", "back", "wait_for", "type",
                     "commit_typing"]


F = TypeVar("F", bound=Callable[..., Awaitable[Any]])


def guarded(func: F) -> F:
    """Browser errors outside the expected ones (page closed, navigation mid-call) become a structured refusal."""
    @functools.wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return await func(*args, **kwargs)
        except PilotError:
            raise
        except Exception as exc:  # noqa: BLE001 - Playwright errors of a live page
            raise PilotError("STUDIO_ACTION_FAILED", "O navegador do estúdio não conseguiu fazer isso agora.",
                             f"A página mudou ou fechou durante a ação ({type(exc).__name__}).",
                             "Espere a página terminar de carregar e tente de novo; se persistir, reabra o estúdio.") from None
    return wrapper  # type: ignore[return-value]


class StudioAction(BaseModel):
    """One interaction with the live page (from the panel or the Coach)."""

    action: ActionName
    x: Optional[int] = Field(None, ge=0, le=4000, description="Coordenada X na tela (click_at).")
    y: Optional[int] = Field(None, ge=0, le=4000, description="Coordenada Y na tela (click_at).")
    selector: str = Field("", max_length=500, description="Seletor CSS do elemento.")
    element: Optional[int] = Field(None, ge=1, le=500, description="Número do elemento na última leitura da tela.")
    value: str = Field("", max_length=2000, description="Texto a digitar ou opção a escolher.")
    text: str = Field("", max_length=500, description="Teclas digitadas direto na tela (type).")
    value_from: ValueFrom = Field("typed", description="Como o valor fica gravado no passo.")
    param: str = Field("", max_length=32, description="Nome do parâmetro, quando value_from é param.")
    key: str = Field("", max_length=40, description="Tecla (Enter, Tab, Escape...).")
    amount: int = Field(0, ge=-20000, le=20000, description="Rolagem em pixels (negativo sobe).")
    url: str = Field("", max_length=2000, description="Endereço para abrir.")
    state: Literal["visible", "attached", "hidden", "detached"] = "visible"
    record: bool = Field(True, description="Gravar a ação como passo da rotina.")


def _step_problems(session: StudioSession, step: Dict[str, Any]) -> List[str]:
    draft = session.routine()
    draft["steps"] = [step]
    return [f"{i.message} ({i.fix})" for i in validate_routine(draft) if i.severity == "error"]


def _record(session: StudioSession, step: Dict[str, Any], record: bool) -> Optional[Dict[str, Any]]:
    if not record:
        return None
    problems = _step_problems(session, step)
    if problems:
        raise PilotError("STEP_NOT_RECORDED", "A ação foi feita, mas não virou passo.", problems[0],
                         "Ajuste o passo à mão no editor, ou repita a ação em outro elemento.")
    session.add_step(step)
    return step


async def _target(session: StudioSession, req: StudioAction) -> str:
    if req.selector.strip():
        return req.selector.strip()
    if req.element:
        if req.element > len(session.elements):
            raise PilotError("ELEMENT_UNKNOWN", f"Não há elemento {req.element} na última leitura da tela.",
                             "Os números valem para a leitura mais recente da tela.",
                             "Leia a tela de novo e use um número da lista nova.")
        return str(session.elements[req.element - 1]["selector"])
    if req.action == "fill":
        focused = await session.page.evaluate(page_js.FOCUSED)
        if focused and focused.get("selector"):
            return str(focused["selector"])
    raise PilotError("MISSING_TARGET", "A ação precisa de um elemento.", "Nenhum seletor nem número de elemento veio.",
                     "Informe o seletor CSS ou o número do elemento da leitura da tela.")


def _param_of(session: StudioSession, text: str) -> str:
    """Name of the input parameter whose example is exactly ``text`` (empty when none)."""
    return next((name for name, example in session.examples.items() if text and example == text), "")


def _password_needs_param() -> PilotError:
    return PilotError("PASSWORD_NEEDS_PARAM", "A senha não foi gravada.",
                      "Senha digitada no Estúdio só é gravada como um parâmetro de entrada, nunca como texto.",
                      "Crie um parâmetro (ex.: senha) com o exemplo igual à senha e escolha Gravar Como Parâmetro.")


def _typed_value(session: StudioSession, req: StudioAction, password: bool) -> tuple:
    """(text typed in the page, value recorded in the step)."""
    name = req.param if req.value_from == "param" else _param_of(session, req.value)
    if req.value_from == "param" and not NAME_RE.match(name or ""):
        raise PilotError("INVALID_NAME", "Nome de parâmetro inválido.",
                         "Use minúsculas, números e _, começando por letra.", "Exemplo: cpf, senha, data_inicio.")
    if name:
        text = req.value or session.examples.get(name, "")
        if not text:
            raise PilotError("PARAM_WITHOUT_EXAMPLE", f"O parâmetro '{name}' não tem exemplo para digitar.",
                             "O Estúdio digita o exemplo do parâmetro na página.",
                             "Preencha o exemplo do parâmetro na rotina ou digite o valor no campo.")
        return text, "{{params." + name + "}}"
    if password:
        raise _password_needs_param()
    return req.value, req.value


@guarded
async def perform(session: StudioSession, req: StudioAction) -> Dict[str, Any]:
    """
    Run one interaction on the live page and record it when asked.

    @pattern Command / Recorder
    @governedBy AGENTS.md#segurança
    @preExecution Open session; ``session.examples`` holds the routine's parameter examples.
    @postExecution ``{"ok", "message", "step"?, "info"?}``; the session version moves on every change.
    """
    engine, page = session.engine, session.page
    step: Optional[Dict[str, Any]] = None
    info: Optional[Dict[str, Any]] = None
    before = _seq(session)  # frames above this may already show the action (they can come before this answer)
    async with session.lock:
        if req.action == "click_at":
            info = await page.evaluate(page_js.ELEMENT_AT, [req.x or 0, req.y or 0])
            if not info:
                raise PilotError("NOTHING_THERE", "Não há elemento nesse ponto.", "O clique caiu fora da página.",
                                 "Clique sobre um botão, link ou campo.")
            if info["kind"] in ("field", "select"):
                await _click(session, info["selector"])
                message = "Campo selecionado: digite o valor." if info["kind"] == "field" else "Escolha uma opção."
                session.changed()
                return {"ok": True, "message": message, "info": info, "seq": before}
            await _click(session, info["selector"])
            step = _record(session, {"action": "click", "selector": info["selector"],
                                     "title": f"Clicar em {info['text']}"[:60] if info["text"] else "Clicar"}, req.record)
        elif req.action == "click":
            selector = await _target(session, req)
            await _click(session, selector)
            step = _record(session, {"action": "click", "title": "Clicar", "selector": selector}, req.record)
        elif req.action == "fill" and req.value_from == "captcha":
            done = await fill_captcha(session, await _target(session, req), TIMEOUT_MS, req.record)
            step = done["steps"][-1] if done["steps"] else None
            session.changed()
            return {"ok": True, "step": step, "url": page.url, "seq": before,
                    "message": f"Captcha resolvido ({done['text_size']} caracteres, {captcha.NAMES[done['service']]})"
                               + (" e gravado em 2 passos." if step else ".")}
        elif req.action in ("fill", "select"):
            selector = await _target(session, req)
            password = bool(await page.evaluate("(s) => { const e = document.querySelector(s); return !!e && e.type === 'password'; }",
                                                selector))
            text, recorded = _typed_value(session, req, password)
            await (engine.fill if req.action == "fill" else engine.select)(selector, text, TIMEOUT_MS)
            used = recorded[len("{{params."):-2] if recorded.startswith("{{params.") else ""
            if used:
                session.params.add(used)
            title = f"Preencher {used}" if used else ("Preencher campo" if req.action == "fill" else "Escolher opção")
            step = _record(session, {"action": req.action, "title": title, "selector": selector, "value": recorded},
                           req.record)
        elif req.action == "press":
            selector = req.selector.strip() or None
            await engine.press(req.key or "Enter", selector, TIMEOUT_MS)
            new = {"action": "press", "title": f"Apertar {req.key or 'Enter'}", "key": req.key or "Enter"}
            if selector:
                new["selector"] = selector
            step = _record(session, new, req.record)
        elif req.action == "scroll":
            await page.mouse.wheel(0, req.amount or 800)  # no pause: the screen stream shows the result
            engine._changed()
            step = _record(session, {"action": "scroll", "title": "Rolar página", "amount": req.amount or 800}, req.record)
        elif req.action == "type":
            await page.keyboard.type(req.text)  # typing on the screen; the field becomes a step on commit_typing
            engine._changed()
        elif req.action == "commit_typing":
            focused = await page.evaluate(page_js.FOCUSED)
            if not focused or focused.get("kind") != "field":
                return {"ok": True, "message": "Nada a gravar: nenhum campo com foco.", "step": None, "url": page.url}
            typed = await page.evaluate("(s) => { const e = document.querySelector(s); return e ? (e.value ?? e.innerText ?? '') : ''; }",
                                        focused["selector"])
            recorded = _screen_value(session, str(typed), bool(focused.get("password")))
            if recorded is None:
                return {"ok": True, "step": None, "url": page.url, "message": "Não gravei a senha: crie um parâmetro "
                        "de entrada com o exemplo igual a ela, ou clique no campo e use Gravar Como Parâmetro."}
            last = session.steps[-1] if session.steps else None
            if last and last.get("action") == "fill" and last.get("selector") == focused["selector"] and req.record:
                last["value"] = recorded  # keep typing in the same field: one step
                step = last
            else:
                used = recorded[len("{{params."):-2] if recorded.startswith("{{params.") else ""
                step = _record(session, {"action": "fill", "title": f"Preencher {used}" if used else "Preencher campo",
                                         "selector": focused["selector"], "value": recorded},
                               req.record)
        elif req.action == "goto":
            await resolve_public_async(req.url)
            await engine.goto(req.url, TIMEOUT_MS)
            step = _record(session, {"action": "goto", "title": "Abrir página", "url": req.url}, req.record)
        elif req.action == "back":
            await page.go_back(timeout=TIMEOUT_MS, wait_until="domcontentloaded")
            engine.url = page.url
            engine._changed()
        elif req.action == "wait_for":
            selector = await _target(session, req)
            await engine.wait_for(selector, req.state, TIMEOUT_MS)
            step = _record(session, {"action": "wait_for", "title": "Esperar elemento", "selector": selector,
                                     "state": req.state}, req.record)
        session.changed()
    message = "Feito." + (" Gravado como passo." if step else "")
    if req.action == "back":
        message = "Voltou uma página (Voltar não vira passo)."
    return {"ok": True, "message": message, "step": step, "info": info, "url": page.url, "seq": before}


async def frame(session: StudioSession) -> bytes:
    """Current screen as JPEG (the visible part); the last good frame while the page is busy."""
    if session.cast is not None and session.cast.frame and session.cast.native:
        return session.cast.frame
    try:
        session.last_frame = await session.page.screenshot(type="jpeg", quality=FRAME_QUALITY, timeout=5000)
    except Exception:  # noqa: BLE001 - navigation in progress: keep showing the previous frame
        pass
    return session.last_frame


@guarded
async def look(session: StudioSession, limit: int = 60) -> Dict[str, Any]:
    """Address, title and the numbered interactive elements, for the Coach to point at."""
    async with session.lock:
        await session.engine._settle(5000)  # a click does not wait for the next page; reading does
        session.elements = await session.page.evaluate(page_js.INTERACTIVE, [limit])
        title = await session.page.title()
    lines = [f"{n}. [{e['kind']}] {e['text'] or e.get('label') or e['tag']} → {e['selector']}"
             + ("" if e.get("in_view") else " (fora da tela)") for n, e in enumerate(session.elements, start=1)]
    return {"url": session.page.url, "title": title, "elements": session.elements, "lines": lines}


async def _click(session: StudioSession, selector: str) -> None:
    """Click without waiting for the next page: the screen shows it loading, and the next action waits its turn."""
    engine = session.engine
    await engine._act(selector, lambda: session.page.click(selector, timeout=TIMEOUT_MS, no_wait_after=True))
    engine.url = session.page.url


def _seq(session: StudioSession) -> int:
    """Current frame number of the studio screen."""
    return session.cast.seq if session.cast is not None else 0


def _screen_value(session: StudioSession, typed: str, password: bool) -> Optional[str]:
    """What typing on the screen records: the example of a parameter becomes the parameter; a password that is not
    one is not recorded."""
    name = _param_of(session, typed)
    if name:
        session.params.add(name)
        return "{{params.%s}}" % name
    return None if password else typed[:2000]


def _field_name(chain: str) -> str:
    """Name of an extracted field from the last class of its selector (``small.author`` -> ``author``)."""
    last = chain.split(" ")[-1] if chain else ""
    for part in reversed(last.split(".")[1:]):
        name = part.replace("\\", "").replace("-", "_").lower()[:32]
        if NAME_RE.match(name):
            return name
    return "imagem" if last.startswith("img") else "texto"


def proposal(picked: Dict[str, Any]) -> Dict[str, Any]:
    """Extraction step for what the person picked on the page."""
    if picked["kind"] == "captcha":
        return {"action": "solve_captcha", "title": "Resolver Captcha", "selector": picked["selector"],
                "service": "padrao", "save_as": "captcha"}
    if picked["kind"] == "table":
        return {"action": "extract_table", "title": "Tabela", "selector": picked["selector"], "save_as": "tabela"}
    if picked["kind"] == "list":
        attr = " @src" if picked.get("image") else ""
        fields = [f"{_field_name(picked['field'])} = {picked['field']}{attr}".rstrip()]
        if picked.get("link") is not None and not picked.get("image"):
            fields.append(f"link = {picked['link']} @href".replace("=  @", "= @"))
        return {"action": "extract_list", "title": "Lista", "selector": picked["block"], "fields": fields,
                "save_as": "itens"}
    return {"action": "extract_text", "title": "Texto", "selector": picked["selector"], "save_as": "texto"}


@guarded
async def next_at(session: StudioSession, x: int, y: int) -> Dict[str, Any]:
    """Selector of a "next page" control, by its classes and position (not by the exact link, which changes)."""
    async with session.lock:
        found = await session.page.evaluate(page_js.NEXT_AT, [x, y])
    if not found:
        raise PilotError("NOTHING_THERE", "Não há elemento nesse ponto.", "O clique caiu fora da página.",
                         "Clique sobre o botão ou link de próxima página.")
    return {"ok": True, "selector": found["selector"], "text": found["text"],
            "message": f"Próxima página: {found['text'] or found['selector']}."}


@guarded
async def pick(session: StudioSession, x: int, y: int) -> Dict[str, Any]:
    async with session.lock:
        picked = await session.page.evaluate(page_js.PICK, [x, y])
    if not picked:
        raise PilotError("NOTHING_THERE", "Não há elemento nesse ponto.", "O clique caiu fora da página.",
                         "Clique sobre o dado que quer extrair.")
    return await try_extract(session, proposal(picked))


async def _highlight(session: StudioSession, step: Dict[str, Any], label: str) -> None:
    """Mark on the live page what the step read (it fades after 4 s); a selector the page can't use marks nothing."""
    selector = str(step.get("selector") or ("table" if step.get("action") == "extract_table" else ""))
    if not selector or selector.startswith(("text=", "xpath=", "//")):
        return
    try:
        await session.page.evaluate(page_js.HIGHLIGHT, [selector, label])
        session.engine._changed()
    except Exception:  # noqa: BLE001 - only a visual mark: the result was already shown
        return


def _solver(session: StudioSession) -> Any:
    """Captcha solving with the keys of the person who opened the studio (for the ia service)."""
    async def solve(image: bytes, service: str) -> Dict[str, str]:
        return await captcha.solve(image, service, session.secret, model=CurrentCall())
    return solve


@guarded
async def try_extract(session: StudioSession, step: Dict[str, Any], add: bool = False) -> Dict[str, Any]:
    """Run an extraction step on the current page (no pagination) and show what it gives; ``add`` records it."""
    if step.get("action") not in EXTRACT_ACTIONS:
        raise PilotError("NOT_AN_EXTRACTION", "Só passos de extração ou conferência podem ser testados aqui.",
                         f"A ação '{step.get('action')}' mexe na página.", "Use as ações do estúdio para interagir.")
    problems = _step_problems(session, step)
    if problems:
        raise PilotError("INVALID_STEP", "O passo de extração tem um problema.", problems[0], "Corrija e teste de novo.")
    trial = {k: v for k, v in step.items() if k not in ("next_selector", "max_pages")}
    scope = Scope()
    env = StepEnv(scope, _no_files, asyncio.sleep, _never_cancelled, TIMEOUT_MS, _solver(session))
    async with session.lock:
        await session.page.evaluate(page_js.CLEAR_HIGHLIGHT)  # an old frame must never be read as page data
        detail = await run_step(session.engine, trial, env)
    value = scope.vars.get(str(step.get("save_as") or ""))
    rows = value if isinstance(value, list) else None
    preview = rows[:PREVIEW_ROWS] if rows is not None else value
    added = None
    if add:
        added = session.add_step(dict(step))
    count = len(rows) if rows is not None else (1 if value not in (None, "") else 0)
    await _highlight(session, step, f"{'Adicionado' if add else 'Testado'}: {count} resultado(s)")
    return {"ok": True, "step": step, "preview": preview, "count": count, "detail": detail, "added_at": added,
            "message": f"O passo dá {count} resultado(s) nesta página." + (" Adicionado à rotina." if add else "")}


async def replay(session: StudioSession, steps: List[Dict[str, Any]], params: Dict[str, str]) -> Dict[str, Any]:
    """Run the steps of an existing routine to reach where it stops; stops (without failing) at the first problem."""
    scope = Scope(params=params)
    env = StepEnv(scope, _no_files, asyncio.sleep, _never_cancelled, TIMEOUT_MS, _solver(session))
    done = 0
    for n, step in enumerate(steps, start=1):
        if step.get("action") in SKIP_ON_REPLAY:
            continue
        try:
            async with session.lock:
                await run_step(session.engine, step, env)
        except PilotError as exc:
            return {"replayed": done, "stopped_at": n, "message": f"Parou no passo {n}: {exc.what} {exc.fix}"}
        done += 1
    return {"replayed": done, "stopped_at": None, "message": f"{done} passo(s) reproduzido(s)."}


async def _no_files(_file: Any) -> None:
    return None


def _never_cancelled() -> None:
    return None
