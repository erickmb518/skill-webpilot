# -*- coding: utf-8 -*-
"""
nexstudio_skill/app.py - ``Skill``: the MCP server of a nexStudio skill plugin, built from its manifest.

The SDK serves the manifest (``/.well-known/nexstudio-skill.json``) and the documents it declares, checks the call
token of every MCP call, and implements the four mandatory tools (``<domain>_status``, ``_validate``, ``_execute`` and
``_cancel``). The developer writes only the rules of the skill: one executor per artifact type, optional extra
validation, and the domain tools (``@skill.tool(scope=...)``).
"""
import asyncio
import json
from pathlib import Path
from typing import Annotated, Any, Callable, Dict, List, Literal, Optional, Union

from fastmcp import FastMCP
from jsonschema import Draft202012Validator
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from .auth import KeySet, TokenGate, current_call
from .contract.manifest import MANIFEST_PATH, Manifest
from .contract.tools import SCOPE_META_KEY, ValidationIssue, name_problem, tool_name
from .contract.version import CONTRACT_VERSION
from .host import HostClient
from .run import Executor, Run, drive

ScopeName = Literal["read", "draft", "production"]
ExtraValidator = Callable[[Dict[str, Any]], List[ValidationIssue]]


def _schema_issues(schema: Dict[str, Any], artifact: Dict[str, Any]) -> List[ValidationIssue]:
    issues = []
    for err in sorted(Draft202012Validator(schema).iter_errors(artifact), key=lambda e: list(e.absolute_path)):
        path = ".".join(str(p) for p in err.absolute_path)
        issues.append(ValidationIssue(path=path, code=f"SCHEMA_{err.validator}".upper()[:64],
                                      message=err.message[:500],
                                      fix=f"Corrija '{path or 'o artefato'}' conforme o esquema do tipo."[:500]))
    return issues


class Skill:
    """A skill plugin. Create one per service, register executors and tools, then serve ``skill.asgi_app()``."""

    def __init__(self, manifest: Union[Dict[str, Any], str, Path], *, root: Union[str, Path, None] = None,
                 instructions: str = "", keys: Optional[KeySet] = None) -> None:
        if isinstance(manifest, (str, Path)):
            path = Path(manifest)
            root = root or path.parent
            manifest = json.loads(path.read_text(encoding="utf-8"))
        self.raw_manifest: Dict[str, Any] = manifest
        self.manifest = Manifest.model_validate(manifest)  # an invalid manifest stops the service at startup
        self.root = Path(root or ".")
        self.domain = self.manifest.mcp.domain
        self.keys = keys or KeySet.from_env()
        self.executors: Dict[str, Executor] = {}
        self.validators: Dict[str, ExtraValidator] = {}
        self.runs: Dict[str, Run] = {}
        self._tasks: Dict[str, asyncio.Task] = {}
        self.mcp = FastMCP(self.manifest.id, instructions=instructions)
        self._register_required()

    # -- developer API -------------------------------------------------------------------------------------------

    def executor(self, artifact_type: str) -> Callable[[Executor], Executor]:
        """Register the executor of an artifact type (``async def run(run: Run) -> dict``)."""
        self._known_type(artifact_type)

        def register(func: Executor) -> Executor:
            self.executors[artifact_type] = func
            return func
        return register

    def validator(self, artifact_type: str) -> Callable[[ExtraValidator], ExtraValidator]:
        """
        Register rules beyond the JSON Schema (``def check(artifact) -> list[ValidationIssue]``). An issue with
        ``severity="warning"`` is something still missing: the draft is saved and publishing waits for it.
        """
        self._known_type(artifact_type)

        def register(func: ExtraValidator) -> ExtraValidator:
            self.validators[artifact_type] = func
            return func
        return register

    def tool(self, *, scope: ScopeName, name: Optional[str] = None) -> Callable[[Callable], Callable]:
        """Register a domain tool. The name must be ``<domain>_<action>``; describe every parameter."""

        def register(func: Callable) -> Callable:
            full = name or func.__name__
            problem = name_problem(self.domain, full)
            if problem:
                raise ValueError(f"nome de ferramenta inválido: {problem}")
            self.mcp.tool(name=full, meta={SCOPE_META_KEY: scope})(func)
            return func
        return register

    def panel_api(self, path: str, methods: Optional[List[str]] = None) -> Callable:
        """Route a panel page calls with its panel token; the handler gets ``(request, PanelContext)`` (``panels.py``)."""
        from .panels import panel_api

        return panel_api(self, path, methods or ["GET"])

    def asgi_app(self) -> Any:
        """ASGI application: manifest, documents and the MCP endpoint behind the token gate."""
        if not self.keys.configured:
            raise RuntimeError("defina NEXSTUDIO_JWKS_URL (produção) ou NEXSTUDIO_PUBLIC_KEY (testes) para conferir "
                               "os tokens do nexStudio")
        self._register_routes()
        app = self.mcp.http_app(path=self.manifest.mcp.path, stateless_http=True, json_response=True)
        return TokenGate(app, self.keys, self.manifest.id, self.manifest.mcp.path)

    def serve(self, host: str = "0.0.0.0", port: int = 8000) -> None:  # pragma: no cover - entry point
        import uvicorn

        uvicorn.run(self.asgi_app(), host=host, port=port)

    # -- internals -----------------------------------------------------------------------------------------------

    def _known_type(self, artifact_type: str) -> None:
        if self.manifest.artifact_type(artifact_type) is None:
            raise ValueError(f"tipo de artefato '{artifact_type}' não está no manifesto")

    def _register_routes(self) -> None:
        if getattr(self, "_routes_done", False):
            return
        self._routes_done = True

        @self.mcp.custom_route(f"/{MANIFEST_PATH.lstrip('/')}", methods=["GET"])
        async def manifest(_: Request) -> Response:
            return JSONResponse(self.raw_manifest)

        for doc_path in self.manifest.docs.model_dump().values():
            file = (self.root / doc_path).resolve()

            async def serve_doc(_: Request, file: Path = file) -> Response:
                if not file.is_file():
                    return PlainTextResponse("documento não encontrado", status_code=404)
                return PlainTextResponse(file.read_text(encoding="utf-8"), media_type="text/markdown")

            self.mcp.custom_route(f"/{doc_path.lstrip('/')}", methods=["GET"])(serve_doc)

        from .panels import register_pages

        register_pages(self)

    def _register_required(self) -> None:
        domain, skill = self.domain, self
        read, production = {SCOPE_META_KEY: "read"}, {SCOPE_META_KEY: "production"}

        @self.mcp.tool(name=tool_name(domain, "status"), meta=read)
        def status() -> Dict[str, Any]:
            """Mostra se a habilidade está pronta, a versão do plugin e a versão do contrato."""
            ready = all(t.type in skill.executors for t in skill.manifest.artifact_types)
            return {"ok": ready, "version": skill.manifest.version, "contract_version": CONTRACT_VERSION}

        @self.mcp.tool(name=tool_name(domain, "validate"), meta=read)
        def validate(
            artifact_type: Annotated[str, Field(description="Tipo do artefato, como declarado no manifesto.")],
            artifact: Annotated[Dict[str, Any], Field(description="Conteúdo do artefato a conferir.")],
        ) -> Dict[str, Any]:
            """Confere um artefato antes de gravar ou publicar e devolve cada problema com o caminho e a correção."""
            return skill.validate_artifact(artifact_type, artifact)

        @self.mcp.tool(name=tool_name(domain, "execute"), meta=production)
        async def execute(
            execution_id: Annotated[str, Field(description="Id da execução criada pelo nexStudio.")],
            artifact_type: Annotated[str, Field(description="Tipo do artefato executado.")],
            artifact: Annotated[Dict[str, Any], Field(description="Conteúdo do artefato na versão executada.")],
            input: Annotated[Dict[str, Any], Field(description="Entrada da execução (input_schema do tipo).")],
            run_version: Annotated[str, Field(description="'draft' (rascunho) ou 'published' (publicado).")],
        ) -> Dict[str, Any]:
            """Começa uma execução em segundo plano e responde na hora; o andamento vai ao nexStudio."""
            return skill.start_run(execution_id, artifact_type, artifact, input, run_version)

        @self.mcp.tool(name=tool_name(domain, "cancel"), meta=production)
        def cancel(execution_id: Annotated[str, Field(description="Id da execução a interromper.")]) -> Dict[str, Any]:
            """Pede o fim de uma execução em andamento; ela termina como cancelada."""
            run = skill.runs.get(execution_id)
            if run is None:
                return {"cancelling": False}
            run.request_cancel()
            return {"cancelling": True}

    def validate_artifact(self, artifact_type: str, artifact: Dict[str, Any]) -> Dict[str, Any]:
        """JSON Schema of the type, then the extra rules of the developer."""
        declared = self.manifest.artifact_type(artifact_type)
        if declared is None:
            issue = ValidationIssue(path="", code="UNKNOWN_ARTIFACT_TYPE", message=f"tipo '{artifact_type}' desconhecido",
                                    fix="Use um dos tipos declarados em 'artifact_types' do manifesto.")
            return {"valid": False, "errors": [issue.model_dump()]}
        issues = _schema_issues(declared.schema_, artifact)
        extra = self.validators.get(artifact_type)
        if not issues and extra is not None:
            issues = list(extra(artifact))
        errors = [i.model_dump() for i in issues if i.severity != "warning"]
        warnings = [i.model_dump() for i in issues if i.severity == "warning"]
        return {"valid": not errors, "errors": errors, "warnings": warnings}

    def start_run(self, execution_id: str, artifact_type: str, artifact: Dict[str, Any], input: Dict[str, Any],
                  run_version: str) -> Dict[str, Any]:
        """Accept the execution and start the executor in the background (answers in milliseconds)."""
        executor = self.executors.get(artifact_type)
        call = current_call()
        if executor is None or execution_id in self.runs or not call.host_url or not call.host_token:
            return {"accepted": False}
        run = Run(execution_id=execution_id, artifact_type=artifact_type, artifact=artifact, input=input,
                  run_version=run_version, call=call, host=HostClient(call.host_url, call.host_token, execution_id))
        self.runs[execution_id] = run
        heartbeat = self.manifest.artifact_type(artifact_type).execution.heartbeat_seconds  # type: ignore[union-attr]

        async def go() -> None:
            try:
                await drive(run, executor, heartbeat)
            finally:
                self.runs.pop(execution_id, None)
                self._tasks.pop(execution_id, None)

        self._tasks[execution_id] = asyncio.get_running_loop().create_task(go())
        return {"accepted": True}
