# -*- coding: utf-8 -*-
"""
webpilot_core/studio/service.py - Use cases of the live studio, shared by the panel routes and the Coach tools.
"""
from typing import Any, Callable, Dict, List, Literal, Optional

from webpilot_core.ai import choose
from webpilot_core.routine_settings import with_routine
from webpilot_core.engines.browser_engine import BrowserEngine
from webpilot_core.errors import PilotError
from webpilot_core.studio.actions import TIMEOUT_MS, replay
from webpilot_core.engines.base import DEFAULT_VIEWPORTS
from webpilot_core.proxy import proxy_from
from webpilot_core.studio.screencast import Screencast
from webpilot_core.studio.session import Key, StudioSession, store
from webpilot_core.templating import Scope, references

StepsOperation = Literal["list", "remove", "clear", "set", "move"]


def error_body(exc: PilotError) -> Dict[str, Any]:
    """Structured refusal (what failed, why, how to fix), with the short message the Coach reads."""
    return {**exc.as_answer(), "what": exc.what, "why": exc.why, "fix": exc.fix}


async def open_studio(key: Key, start_url: str, *, steps: Optional[List[Dict[str, Any]]] = None,
                      declared: Optional[List[Any]] = None, values: Optional[Dict[str, str]] = None,
                      secret: Callable[[str], str] = lambda _n: "", do_replay: bool = False,
                      viewport: str = "desktop", model: Any = None, ai_model: str = "",
                      options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Open the person's studio at ``start_url`` (a previous one is closed), optionally loading and replaying steps.

    @pattern Use Case
    @governedBy AGENTS.md#segurança
    @preExecution ``key`` from a verified token; the browser server configured.
    @postExecution Open session at the page; ``PilotError`` when the address is refused or the browser is missing.
    """
    choose(model, ai_model)  # an unknown model stops here, before the browser opens
    secret = with_routine(options, secret)  # captcha and proxy: the routine's settings + the person's secrets
    examples = _examples(declared)
    values = {**examples, **dict(values or {})}
    url = Scope(params=values).render((start_url or "").strip())
    if not url or "{{" in url:
        raise PilotError("URL_HAS_PARAMS", "O endereço inicial precisa de valores para abrir.",
                         "Ele tem parâmetros ({{params.*}}) sem valor.",
                         "Informe valores de exemplo para os parâmetros, ou um endereço já preenchido.")
    proxy = await proxy_from(secret)
    engine = BrowserEngine(viewport=viewport, load_media=True, proxy=proxy)  # the person watches the page: show images
    await engine.open()
    session = await store.open(key, engine)
    try:
        await engine.goto(url, TIMEOUT_MS)
    except PilotError:
        await store.close(key)
        raise
    width, height = DEFAULT_VIEWPORTS.get(viewport, DEFAULT_VIEWPORTS["desktop"])
    session.cast = Screencast(engine._context, engine._page, width, height)
    session.start_url = start_url.strip()
    session.examples = {k: v for k, v in values.items() if v}
    session.secret = secret
    session.model = model
    session.ai_model = ai_model.strip()
    session.params = {_name(p) for p in (declared or []) if _name(p)} | set(values)
    session.params |= {name for root, name in references(start_url) if root == "params"}
    report: Dict[str, Any] = {}
    if steps:
        session.steps = [dict(s) for s in steps][:100]
        if do_replay:
            report = await replay(session, session.steps, values)
    session.changed(report.get("message", ""))
    return {**await state(session), "replay": report or None}


def _name(item: Any) -> str:
    return str(item.get("name") or "") if isinstance(item, dict) else str(item or "")


def _examples(declared: Optional[List[Any]]) -> Dict[str, str]:
    """Example values of the routine's input parameters (they fill the login and the address while recording)."""
    out: Dict[str, str] = {}
    for item in declared or []:
        if isinstance(item, dict) and item.get("name") and str(item.get("example") or "").strip():
            out[str(item["name"])] = str(item["example"])
    return out


async def state(session: StudioSession) -> Dict[str, Any]:
    """What the panel and the Coach show: page, recorded steps and the routine draft."""
    try:
        title = await session.page.title()
    except Exception:  # noqa: BLE001 - page navigating
        title = ""
    return {"ok": True, "open": True, "url": session.page.url, "title": title[:200], "version": session.version,
            "notice": session.notice, "steps": session.steps, "params": sorted(session.params),
            "start_url": session.start_url, "blocked": session.engine.blocked, "routine": session.routine(),
            "viewport": list(session.cast.size) if session.cast else None}


def steps_op(session: StudioSession, operation: StepsOperation, index: Optional[int] = None,
             steps: Optional[List[Dict[str, Any]]] = None, to: Optional[int] = None) -> Dict[str, Any]:
    """List, remove, move, clear or replace the recorded steps (the page itself does not change)."""
    def position(i: Optional[int]) -> int:
        if i is None or not 0 <= i < len(session.steps):
            raise PilotError("STEP_INDEX", "Esse passo não existe.", f"A rotina do estúdio tem {len(session.steps)} "
                             "passo(s), numerados a partir de 0.", "Liste os passos e use um número da lista.")
        return i
    if operation == "remove":
        session.steps.pop(position(index))
    elif operation == "move":
        item = session.steps.pop(position(index))
        session.steps.insert(max(0, min(to if to is not None else len(session.steps), len(session.steps))), item)
    elif operation == "clear":
        session.steps.clear()
    elif operation == "set":
        session.steps = [dict(s) for s in (steps or [])][:100]
    if operation != "list":
        session.changed()
    lines = [f"{n}. {s.get('title') or s.get('action')}" for n, s in enumerate(session.steps)]
    return {"ok": True, "steps": session.steps, "routine": session.routine(), "version": session.version,
            "message": ("Passos: " + "; ".join(lines)) if lines else "Nenhum passo gravado ainda."}
