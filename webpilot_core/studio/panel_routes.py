# -*- coding: utf-8 -*-
"""
webpilot_core/studio/panel_routes.py - API of the Studio panel (``/panels/studio/*``), behind the panel token.

The panel page (``panels/studio.html``) shows the live page, sends clicks, typing and scrolling, picks data to extract
and sends the recorded steps to the editor. The person is the one of the panel token; the Coach tools of the same
person drive the same session.
"""
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from webpilot_core.errors import PilotError
from webpilot_core.studio import actions
from webpilot_core.studio.screencast import next_frame
from webpilot_core.studio.service import StepsOperation, error_body, open_studio, state, steps_op
from webpilot_core.studio.session import Key, not_open, store

BASE = "/panels/studio"
SCRIPT = Path(__file__).resolve().parents[2] / "panels" / "studio.js"


class OpenBody(BaseModel):
    start_url: str = Field(min_length=1, max_length=2000)
    steps: Optional[List[Dict[str, Any]]] = None
    params: List[Union[str, Dict[str, str]]] = Field(default_factory=list, max_length=20)
    replay: bool = False
    viewport: str = "desktop"
    ai_model: str = Field(default="", max_length=40)
    options: Dict[str, Any] = Field(default_factory=dict, description="options da rotina (captcha e proxy).")


class PickBody(BaseModel):
    x: int = Field(ge=0, le=4000)
    y: int = Field(ge=0, le=4000)


class ExtractBody(BaseModel):
    step: Dict[str, Any]
    add: bool = False


class StepsBody(BaseModel):
    operation: StepsOperation = "list"
    index: Optional[int] = Field(None, ge=0)
    to: Optional[int] = Field(None, ge=0)
    steps: Optional[List[Dict[str, Any]]] = None


def _refusal(exc: PilotError) -> JSONResponse:
    return JSONResponse(error_body(exc), status_code=422)


def _invalid(exc: ValidationError) -> JSONResponse:
    first = exc.errors()[0]
    where = ".".join(str(p) for p in first.get("loc", ()))
    return _refusal(PilotError("INVALID_REQUEST", "O pedido do painel veio incompleto.", f"{where}: {first.get('msg')}",
                               "Recarregue o painel e tente de novo."))


async def _body(request: Request) -> Dict[str, Any]:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def register(skill: Any) -> None:
    """Add the Studio panel routes to the plugin."""

    def key_of(ctx: Any) -> Key:
        return store.key(ctx.tenant_id, ctx.user)

    async def session_of(ctx: Any) -> Any:
        """The person's session, with nexStudio's AI of this request (each panel request brings a fresh token)."""
        session = await store.get(key_of(ctx))
        if getattr(ctx, "model_token", ""):
            session.model = ctx
        return session

    @skill.mcp.custom_route("/panels/studio.js", methods=["GET"])
    async def script(_: Request) -> Response:  # public like the page itself: no data, only code
        return Response(SCRIPT.read_text(encoding="utf-8"), media_type="text/javascript",
                        headers={"Referrer-Policy": "no-referrer", "Access-Control-Allow-Origin": "*"})

    @skill.panel_api(f"{BASE}/open", methods=["POST"])
    async def open_route(request: Request, ctx: Any) -> Response:
        try:
            body = OpenBody.model_validate(await _body(request))
            return JSONResponse(await open_studio(key_of(ctx), body.start_url, steps=body.steps, declared=body.params,
                                                  secret=ctx.secret, do_replay=body.replay, viewport=body.viewport,
                                                  model=ctx, ai_model=body.ai_model,
                                                  options=body.options))
        except ValidationError as exc:
            return _invalid(exc)
        except PilotError as exc:
            return _refusal(exc)

    @skill.panel_api(f"{BASE}/state", methods=["GET"])
    async def state_route(request: Request, ctx: Any) -> Response:
        try:
            session = store.peek(key_of(ctx))
            if session is None:
                return JSONResponse({"ok": True, "open": False})
            session.touch()
            return JSONResponse(await state(session))
        except PilotError as exc:
            return _refusal(exc)

    @skill.panel_api(f"{BASE}/frame", methods=["GET"])
    async def frame_route(request: Request, ctx: Any) -> Response:
        try:
            session = await session_of(ctx)
        except PilotError as exc:
            return _refusal(exc)
        data = await actions.frame(session)
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store",
                                                                "X-Studio-Version": str(session.version)})

    @skill.panel_api(f"{BASE}/live", methods=["GET"])
    async def live_route(request: Request, ctx: Any) -> Response:
        """Newest frame after ``?after=N``: 8-byte frame number, 4-byte length + JSON {y, h, url, vw, vh}, the JPEG."""
        key = key_of(ctx)
        try:
            session = await store.get(key)
            after = int(request.query_params.get("after", "-1"))
        except PilotError as exc:
            return _refusal(exc)
        except ValueError:
            return _refusal(PilotError("INVALID_REQUEST", "Pedido inválido.", "after deve ser um número.",
                                       "Mande o número do último quadro recebido."))
        if session.cast is None:
            return _refusal(PilotError("STUDIO_NOT_OPEN", "O estúdio não tem tela.", "A sessão não terminou de abrir.",
                                       "Reabra o estúdio."))
        seq, data = await next_frame(session.cast, after, session.touch, lambda: store.peek(key) is session)
        return Response(seq.to_bytes(8, "big") + session.cast.header() + data, media_type="application/octet-stream",
                        headers={"Cache-Control": "no-store"})

    @skill.panel_api(f"{BASE}/map", methods=["GET"])
    async def map_route(request: Request, ctx: Any) -> Response:
        """The whole page, small: 4-byte length + JSON {h, url, w} followed by the JPEG."""
        try:
            session = await session_of(ctx)
            if session.cast is None:
                raise not_open()
            try:  # a map taken while the page loads would be blank; wait outside the lock so clicks are not held
                await session.page.wait_for_load_state("load", timeout=8000)
            except Exception:  # noqa: BLE001 - slow page: take what is there
                pass
            async with session.lock:
                meta, data = await session.cast.page_map()
        except PilotError as exc:
            return _refusal(exc)
        except Exception as exc:  # noqa: BLE001 - page navigating while it was captured
            return _refusal(PilotError("STUDIO_ACTION_FAILED", "Não consegui capturar a página inteira agora.",
                                       f"A página mudou durante a captura ({type(exc).__name__}).",
                                       "O painel tenta de novo sozinho; nada a fazer."))
        head = json.dumps(meta).encode()
        return Response(len(head).to_bytes(4, "big") + head + data, media_type="application/octet-stream",
                        headers={"Cache-Control": "no-store"})

    @skill.panel_api(f"{BASE}/act", methods=["POST"])
    async def act_route(request: Request, ctx: Any) -> Response:
        try:
            req = actions.StudioAction.model_validate(await _body(request))
            return JSONResponse(await actions.perform(await session_of(ctx), req))
        except ValidationError as exc:
            return _invalid(exc)
        except PilotError as exc:
            return _refusal(exc)

    @skill.panel_api(f"{BASE}/pick", methods=["POST"])
    async def pick_route(request: Request, ctx: Any) -> Response:
        try:
            body = PickBody.model_validate(await _body(request))
            return JSONResponse(await actions.pick(await session_of(ctx), body.x, body.y))
        except ValidationError as exc:
            return _invalid(exc)
        except PilotError as exc:
            return _refusal(exc)

    @skill.panel_api(f"{BASE}/next", methods=["POST"])
    async def next_route(request: Request, ctx: Any) -> Response:
        try:
            body = PickBody.model_validate(await _body(request))
            return JSONResponse(await actions.next_at(await session_of(ctx), body.x, body.y))
        except ValidationError as exc:
            return _invalid(exc)
        except PilotError as exc:
            return _refusal(exc)

    @skill.panel_api(f"{BASE}/extract", methods=["POST"])
    async def extract_route(request: Request, ctx: Any) -> Response:
        try:
            body = ExtractBody.model_validate(await _body(request))
            return JSONResponse(await actions.try_extract(await session_of(ctx), body.step, add=body.add))
        except ValidationError as exc:
            return _invalid(exc)
        except PilotError as exc:
            return _refusal(exc)

    @skill.panel_api(f"{BASE}/steps", methods=["POST"])
    async def steps_route(request: Request, ctx: Any) -> Response:
        try:
            body = StepsBody.model_validate(await _body(request))
            return JSONResponse(steps_op(await session_of(ctx), body.operation, body.index, body.steps, body.to))
        except ValidationError as exc:
            return _invalid(exc)
        except PilotError as exc:
            return _refusal(exc)

    @skill.panel_api(f"{BASE}/close", methods=["POST"])
    async def close_route(request: Request, ctx: Any) -> Response:
        try:
            closed = await store.close(key_of(ctx))
        except PilotError as exc:
            return _refusal(exc)
        return JSONResponse({"ok": True, "closed": closed})
