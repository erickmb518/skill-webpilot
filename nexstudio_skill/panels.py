# -*- coding: utf-8 -*-
"""
nexstudio_skill/panels.py - Plugin panels (``custom_panel``): the page nexStudio draws isolated and its own API.

nexStudio loads ``<plugin>/<path>`` of each panel in ``custom_panels`` inside a sandboxed frame (no same origin, so the
page origin is ``null``) and hands it a short panel token by ``postMessage`` (``contract/panel.py``). The SDK serves
the page from the file at ``path`` (relative to the plugin root) and, with ``@skill.panel_api``, the routes the page
calls with ``Authorization: Bearer <panel token>``: the token is checked (``purpose=skill_panel``, this plugin as
audience) and CORS answers the sandboxed page. A call token is refused there, and a panel token is refused on MCP.
"""
import json
from typing import Any, Awaitable, Callable, List

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from .auth import PanelContext, TokenRefused, verify_panel
from .contract.tools import HEADER_MODEL_TOKEN, HEADER_MODEL_URL

PanelHandler = Callable[[Request, PanelContext], Awaitable[Any]]

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Authorization, Content-Type",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Max-Age": "600",
}


def _refused(reason: str) -> Response:
    body = {"type": "about:blank", "title": "Unauthorized", "status": 401,
            "detail": f"Painel recusado: {reason}. Como corrigir: abra o painel pelo nexStudio, que entrega um token "
                      "de painel de 5 minutos e o renova."}
    return Response(json.dumps(body, ensure_ascii=False), status_code=401, media_type="application/problem+json",
                    headers=CORS_HEADERS)


def register_pages(skill: Any) -> None:
    """Serve the HTML page of every declared panel from the plugin files."""
    for panel in skill.manifest.custom_panels:
        file = (skill.root / panel.path.lstrip("/")).resolve()

        async def page(_: Request, file: Any = file) -> Response:
            if not file.is_file():
                return HTMLResponse("painel não encontrado", status_code=404)
            return HTMLResponse(file.read_text(encoding="utf-8"), headers={"Referrer-Policy": "no-referrer"})

        skill.mcp.custom_route(f"/{panel.path.lstrip('/')}", methods=["GET"])(page)


def panel_api(skill: Any, path: str, methods: List[str]) -> Callable[[PanelHandler], PanelHandler]:
    """Route called by a panel page, behind the panel token; the handler gets ``(request, PanelContext)``."""
    if path.rstrip("/") == skill.manifest.mcp.path.rstrip("/") or path.startswith(skill.manifest.mcp.path.rstrip("/") + "/"):
        raise ValueError("a rota do painel não pode ficar dentro do caminho do MCP")

    def register(handler: PanelHandler) -> PanelHandler:
        async def endpoint(request: Request) -> Response:
            if request.method == "OPTIONS":
                return Response(status_code=204, headers=CORS_HEADERS)
            try:
                ctx = await verify_panel(skill.keys, skill.manifest.id, request.headers.get("authorization", ""),
                                         request.headers.get("x-user-secrets", ""),
                                         request.headers.get(HEADER_MODEL_URL.lower(), ""),
                                         request.headers.get(HEADER_MODEL_TOKEN.lower(), ""))
            except TokenRefused as exc:
                return _refused(str(exc))
            result = await handler(request, ctx)
            if isinstance(result, Response):
                result.headers.update(CORS_HEADERS)
                return result
            return JSONResponse(result, headers=CORS_HEADERS)

        skill.mcp.custom_route(path, methods=[*methods, "OPTIONS"])(endpoint)
        return handler
    return register
