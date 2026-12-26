# -*- coding: utf-8 -*-
"""
dev/console.py - Local test console: the plugin, a host API and a web page to manage and run saved routines.

It plays the nexStudio on this machine, the same way the validation does (``nexstudio_skill.testing``): the plugin
answers MCP over HTTP with tokens signed by a key made for the session and executions report to an in-memory host
API. Routines are saved by ``dev/routines.py`` (list, input parameters, activate, delete, webhook); the page never
shows their code. Nothing here goes to production.

    .venv/bin/python dev/console.py            # http://127.0.0.1:8790
    BROWSER_WS_ENDPOINT=ws://127.0.0.1:3999/ .venv/bin/python dev/console.py   # with the Browser engine

The person's keys typed on the page go to the plugin in ``X-User-Secrets`` and stay in memory only.
"""
import asyncio
import base64
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import skill  # noqa: E402
from dev.platform_sim import PlatformModel  # noqa: E402
from webpilot_core.ai import AIConfig  # noqa: E402
from dev.chat import chat_turn  # noqa: E402
from dev.routines import Routines, RoutineStore  # noqa: E402
from nexstudio_skill.auth import PURPOSE_PANEL  # noqa: E402
from nexstudio_skill.contract.tools import HEADER_HOST_TOKEN, HEADER_HOST_URL, HEADER_USER_SECRETS  # noqa: E402
from nexstudio_skill.local_host import LocalHost  # noqa: E402
from nexstudio_skill.testing import local_harness  # noqa: E402

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("CONSOLE_PORT", "8790"))
RUN_TOKEN_TTL = 1800
DONE = ("succeeded", "failed", "cancelled")


class NamedFilesHost(LocalHost):
    """Host API that also remembers the name of each uploaded file, for the download links of the page."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.names: Dict[str, Dict[str, str]] = {}

    async def _upload(self, request: Request) -> Response:
        response = await super()._upload(request)
        if response.status_code == 200:
            body = json.loads(bytes(response.body))
            self.names.setdefault(request.path_params["eid"], {})[body["id"]] = body["filename"]
        return response


class Console:
    """Routes of the page over a running plugin and host API."""

    def __init__(self, client: Any, host: NamedFilesHost, host_url: str, plugin_url: str) -> None:
        self.client, self.host, self.host_url, self.plugin_url = client, host, host_url, plugin_url
        self.panel_secrets: Dict[str, str] = {}  # keys of the page, added to panel requests as nexStudio does
        self.domain = skill.manifest.mcp.domain
        self.artifact_type = skill.manifest.artifact_types[0]
        self.store = RoutineStore(HERE / ".rotinas.json")
        self.platform = PlatformModel(f"http://127.0.0.1:{PORT}")  # stand-in for nexStudio's AI
        self.routines = Routines(self.store, self.launch, self.wait, lambda: dict(self.panel_secrets))

    @staticmethod
    def _secrets_header(secrets: Optional[Dict[str, str]]) -> Dict[str, str]:
        filled = {k: v for k, v in (secrets or {}).items() if isinstance(v, str) and v}
        if not filled:
            return {}
        raw = base64.urlsafe_b64encode(json.dumps(filled).encode()).decode().rstrip("=")
        return {HEADER_USER_SECRETS: raw}

    async def _call(self, name: str, arguments: Dict[str, Any], extra: Dict[str, str]) -> Dict[str, Any]:
        if not self.client.skill_id:
            await self.client.fetch_manifest()  # the plugin id is the audience of the call tokens
        outcome = await self.client.call_tool(name, arguments, extra_headers={**self.platform.headers(), **extra})
        if not outcome.ok:
            return {"ok": False, "message": outcome.error or "a ferramenta falhou"}
        return outcome.structured or {"ok": True}

    async def page(self, request: Request) -> Response:
        return FileResponse(HERE / "console.html")

    async def script(self, request: Request) -> Response:
        return FileResponse(HERE / "console.js", media_type="text/javascript")

    async def info(self, request: Request) -> Response:
        browser = bool((os.environ.get("BROWSER_WS_ENDPOINT") or "").strip())
        name = skill.raw_manifest.get("name")
        name = name.get("pt-BR", "") if isinstance(name, dict) else str(name or "")
        return JSONResponse({"name": name, "version": skill.manifest.version, "browser": browser})

    @staticmethod
    def _with_proxy(options: Any, keys: Dict[str, str]) -> Dict[str, Any]:
        """The console keeps the proxy address in the page (WEB_PROXY); nexStudio keeps it in ``options.proxy_url``."""
        out = dict(options or {})
        if not out.get("proxy_url") and str(keys.get("WEB_PROXY") or "").strip():
            out["proxy_url"] = str(keys["WEB_PROXY"]).strip()
        return out

    async def launch(self, artifact: Dict[str, Any], values: List[Dict[str, str]], keys: Dict[str, str],
                     run_version: str) -> Tuple[bool, str]:
        """Start an execution of ``artifact`` (as nexStudio does); ``(True, execution_id)`` or ``(False, why)``."""
        artifact = {**artifact, "options": self._with_proxy(artifact.get("options"), keys)}
        execution = self.host.create(self.artifact_type.result_schema)
        headers = {HEADER_HOST_URL: self.host_url, HEADER_HOST_TOKEN: self.host.token(execution.id, RUN_TOKEN_TTL),
                   **self._secrets_header(keys)}
        answer = await self._call(f"{self.domain}_execute", {
            "execution_id": execution.id, "artifact_type": self.artifact_type.type, "artifact": artifact,
            "input": {"params": values}, "run_version": run_version}, headers)
        if answer.get("ok") is False:
            execution.move("failed")
            return False, str(answer.get("message") or "o plugin recusou a execução")
        return True, execution.id

    async def wait(self, eid: str) -> Dict[str, Any]:
        """The finished execution as the webhook answers it: data first, then the whole result."""
        execution = self.host.executions[eid]
        while execution.status not in DONE:
            await asyncio.sleep(0.5)
        result = execution.result or {}
        data = {**({result.get("rows_name") or "linhas": result.get("rows")} if result.get("rows") else {}),
                **(result.get("data") or {})}
        return {"execution_id": eid, "status": execution.status, "data": data, "result": execution.result,
                "error": execution.error}

    def _execution(self, request: Request) -> Any:
        return self.host.executions.get(request.path_params["eid"])

    async def status(self, request: Request) -> Response:
        execution = self._execution(request)
        if execution is None:
            return JSONResponse({"message": "execução não encontrada"}, status_code=404)
        names = self.host.names.get(execution.id, {})
        return JSONResponse({"status": execution.status, "events": execution.events, "result": execution.result,
                             "error": execution.error, "heartbeats": execution.heartbeats,
                             "rejected": execution.rejected,
                             "files": [{"id": fid, "filename": names.get(fid, fid), "size": len(data)}
                                       for fid, data in execution.files.items()]})

    async def file(self, request: Request) -> Response:
        execution = self._execution(request)
        data = execution.files.get(request.path_params["fid"]) if execution else None
        if data is None:
            return JSONResponse({"message": "arquivo não encontrado"}, status_code=404)
        name = self.host.names.get(execution.id, {}).get(request.path_params["fid"], "arquivo")
        kind = "image/png" if name.endswith(".png") else "application/octet-stream"
        disposition = "inline" if kind == "image/png" else f'attachment; filename="{name}"'
        return Response(data, media_type=kind, headers={"Content-Disposition": disposition})

    async def panel_token(self, request: Request) -> Response:
        """Panel token, as nexStudio hands it to the panel frame (5 minutes, ``purpose=skill_panel``)."""
        if not self.client.skill_id:
            await self.client.fetch_manifest()
        return JSONResponse({"token": self.client.token(purpose=PURPOSE_PANEL, ttl=300), "expires_in": 300})

    async def panel_keys(self, request: Request) -> Response:
        """The page's keys for the panel (memory only): nexStudio sends the person's keys with each panel request."""
        body = await request.json()
        self.panel_secrets = {k: v for k, v in (body.get("secrets") or {}).items() if isinstance(v, str) and v}
        self.platform.gemini_key = str(body.get("platform_key") or "").strip()  # never sent to the plugin
        return JSONResponse({"ok": True})

    async def plugin_proxy(self, request: Request) -> Response:
        """The plugin behind ``/plugin/`` (only this port is forwarded to the person's machine); streams pass through."""
        headers = {k: v for k, v in request.headers.items() if k.lower() in ("authorization", "content-type",
                   "access-control-request-method", "access-control-request-headers", "origin")}
        headers.update(self._secrets_header(self.panel_secrets))
        headers.update(self.platform.headers())  # nexStudio adds the AI to panel requests of a hosted plugin
        client = httpx.AsyncClient(timeout=httpx.Timeout(60, read=None))
        query = f"?{request.url.query}" if request.url.query else ""  # live?after=N must reach the plugin
        content = await request.body()
        if request.method == "POST" and request.path_params["path"].endswith("/open") and content:
            data = json.loads(content)
            data["options"] = self._with_proxy(data.get("options"), self.panel_secrets)
            content = json.dumps(data).encode("utf-8")
            headers.pop("content-length", None)
        upstream = client.build_request(request.method, f"{self.plugin_url}/{request.path_params['path']}{query}",
                                        headers=headers, content=content)
        res = await client.send(upstream, stream=True)
        keep = {k: v for k, v in res.headers.items() if k.lower() in ("content-type", "cache-control",
                "x-studio-version", "referrer-policy") or k.lower().startswith("access-control-")}

        async def body() -> Any:
            try:
                async for chunk in res.aiter_raw():
                    yield chunk
            finally:
                await res.aclose()
                await client.aclose()

        return StreamingResponse(body(), status_code=res.status_code, headers=keep)

    async def chat(self, request: Request) -> Response:
        body = await request.json()
        secrets = body.get("secrets") or {}
        item = self.store.get(str(body.get("routine_id") or ""))
        artifact = item["artifact"] if item else {}
        values = [{"name": p["name"], "value": str(p.get("example") or "")} for p in artifact.get("params") or []]

        async def call_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
            if name == "webpilot_studio_open" and args.get("replay_steps", True) and artifact.get("steps"):
                args = {**args, "steps": artifact["steps"], "params": values}
            if name == "webpilot_studio_open":
                args = {**args, "options": self._with_proxy(args.get("options") or artifact.get("options"), secrets)}
            return await self._call(name, args, self._secrets_header(secrets))

        model = AIConfig(self.platform.url, self.platform.token)
        return JSONResponse(await chat_turn(body.get("history") or [], str(body.get("message") or ""), model, call_tool))

    def app(self) -> Starlette:
        return Starlette(routes=[
            Route("/", self.page), Route("/console.js", self.script), Route("/api/info", self.info),
            *self.routines.routes(),
            Route("/api/run/{eid}", self.status), Route("/api/run/{eid}/files/{fid}", self.file),
            Route("/api/panel-token", self.panel_token), Route("/api/panel-keys", self.panel_keys, methods=["POST"]), Route("/api/chat", self.chat, methods=["POST"]),
            Route("/api/model/generate", self.platform.generate, methods=["POST"]),
            Route("/plugin/{path:path}", self.plugin_proxy, methods=["GET", "POST", "OPTIONS"]),
        ])


def main() -> None:
    """Start the plugin and the host API on random local ports, then the page on ``CONSOLE_PORT``."""
    import nexstudio_skill.testing as testing

    testing.LocalHost = NamedFilesHost  # the harness builds the host API: use the one that keeps file names
    with local_harness(skill) as (client, conformance, plugin_url):
        host = conformance.host
        assert isinstance(host, NamedFilesHost)
        console = Console(client, host, conformance.host_url, plugin_url)
        print(f"Plugin em {plugin_url} | Console em http://127.0.0.1:{PORT}", flush=True)
        uvicorn.run(console.app(), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
