# -*- coding: utf-8 -*-
"""
nexstudio_skill/local_host.py - The nexStudio host API in memory, for the plugin's own tests and CI.

Same rules as production: host token of one execution, events numbered from 1 without gaps, nothing accepted after a
final state, ``failed`` needs a structured error, the result must follow ``result_schema``; every refused call is
recorded on the execution (that is what fails ``exec.events_ordered``). ``LocalConformanceHost`` runs the acceptance
scenarios against it, exactly like the installer does.
"""
import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .auth import ISSUER
from .contract.execution import (
    FINAL_STATES, EventBatch, EventSequenceError, FinishRequest, accept_events, can_transition,
)
from .contract.manifest import Manifest
from .contract.tools import HEADER_HOST_TOKEN, HEADER_HOST_URL, ExecuteResult, tool_name
from .contract.validation.protocols import ConformanceRun
from .local_client import LOCAL_TENANT, LocalPluginClient

HOST_AUDIENCE = "nexstudio-host"
PURPOSE_HOST = "skill_host"


@dataclass
class LocalExecution:
    id: str
    result_schema: Dict[str, Any]
    status: str = "queued"
    history: List[str] = field(default_factory=lambda: ["queued"])
    events: List[Dict[str, Any]] = field(default_factory=list)
    heartbeats: int = 0
    cancel_requested: bool = False
    rejected: List[str] = field(default_factory=list)
    result: Optional[Dict[str, Any]] = None
    error: Optional[Dict[str, Any]] = None
    files: Dict[str, bytes] = field(default_factory=dict)

    def move(self, target: str) -> bool:
        if not can_transition(self.status, target):
            return False
        self.status = target
        self.history.append(target)
        return True


class LocalHost:
    """In-memory host API. Mount ``app`` on a local address and give that address to the plugin."""

    def __init__(self, key: Ed25519PrivateKey) -> None:
        self.key = key
        self.executions: Dict[str, LocalExecution] = {}
        self.app = Starlette(routes=[
            Route("/api/skills/host/v1/executions/{eid}/events", self._events, methods=["POST"]),
            Route("/api/skills/host/v1/executions/{eid}/heartbeat", self._heartbeat, methods=["POST"]),
            Route("/api/skills/host/v1/executions/{eid}/finish", self._finish, methods=["POST"]),
            Route("/api/skills/host/v1/executions/{eid}/files", self._upload, methods=["POST"]),
            Route("/api/skills/host/v1/executions/{eid}/files/{fid}", self._download, methods=["GET"]),
        ])

    def create(self, result_schema: Dict[str, Any]) -> LocalExecution:
        execution = LocalExecution(id=uuid.uuid4().hex, result_schema=result_schema)
        self.executions[execution.id] = execution
        return execution

    def token(self, execution_id: str, ttl: int = 600) -> str:
        now = int(time.time())
        return jwt.encode({"iss": ISSUER, "aud": HOST_AUDIENCE, "purpose": PURPOSE_HOST, "tenant_id": LOCAL_TENANT,
                           "execution_id": execution_id, "iat": now, "exp": now + ttl}, self.key, algorithm="EdDSA")

    def _auth(self, request: Request) -> LocalExecution:
        auth = request.headers.get("authorization", "")
        claims = jwt.decode(auth[7:], self.key.public_key(), algorithms=["EdDSA"], audience=HOST_AUDIENCE,
                            issuer=ISSUER)
        execution = self.executions.get(request.path_params["eid"])
        if claims.get("purpose") != PURPOSE_HOST or execution is None or claims.get("execution_id") != execution.id:
            raise PermissionError("token de outra execução")
        return execution

    @staticmethod
    def _problem(status: int, detail: str) -> JSONResponse:
        return JSONResponse({"title": "Refused", "status": status, "detail": detail}, status_code=status)

    def _refuse(self, execution: LocalExecution, status: int, detail: str) -> JSONResponse:
        execution.rejected.append(detail)
        return self._problem(status, detail)

    async def _guard(self, request: Request) -> Any:
        try:
            return self._auth(request)
        except (jwt.PyJWTError, PermissionError) as exc:
            return self._problem(401, f"token de hospedagem inválido: {exc}")

    async def _events(self, request: Request) -> Response:
        execution = await self._guard(request)
        if isinstance(execution, Response):
            return execution
        if execution.status in FINAL_STATES:
            return self._refuse(execution, 409, f"eventos depois do fim ({execution.status})")
        try:
            batch = EventBatch.model_validate(await request.json())
            new, duplicates = accept_events(len(execution.events), batch.events)
        except (ValidationError, EventSequenceError, ValueError) as exc:
            return self._refuse(execution, 422, f"eventos recusados: {exc}")
        execution.events += [e.model_dump() for e in new]
        if new:
            execution.move("running")
        return JSONResponse({"accepted": len(new), "duplicates": duplicates, "last_seq": len(execution.events)})

    async def _heartbeat(self, request: Request) -> Response:
        execution = await self._guard(request)
        if isinstance(execution, Response):
            return execution
        execution.heartbeats += 1
        execution.move("running")
        return JSONResponse({"status": execution.status, "cancel_requested": execution.cancel_requested,
                             "host_token": None})

    async def _finish(self, request: Request) -> Response:
        execution = await self._guard(request)
        if isinstance(execution, Response):
            return execution
        try:
            body = FinishRequest.model_validate(await request.json())
        except (ValidationError, ValueError) as exc:
            return self._refuse(execution, 422, f"fim recusado: {exc}")
        if body.status == "succeeded":
            problems = [e.message for e in Draft202012Validator(execution.result_schema).iter_errors(body.result or {})]
            if problems:
                return self._refuse(execution, 422, f"resultado fora do esquema: {problems[0]}")
        if not execution.move(body.status):
            return self._refuse(execution, 409, f"passagem inválida {execution.status} -> {body.status}")
        execution.result = body.result
        execution.error = body.error.model_dump() if body.error else None
        return JSONResponse({"status": execution.status})

    async def _upload(self, request: Request) -> Response:
        execution = await self._guard(request)
        if isinstance(execution, Response):
            return execution
        name = request.query_params.get("filename", "")
        if not name or "/" in name or "\\" in name or name.startswith("."):
            return self._refuse(execution, 422, "nome de arquivo inválido")
        file_id = uuid.uuid4().hex
        execution.files[file_id] = await request.body()
        return JSONResponse({"id": file_id, "filename": name, "size_bytes": len(execution.files[file_id])})

    async def _download(self, request: Request) -> Response:
        execution = await self._guard(request)
        if isinstance(execution, Response):
            return execution
        data = execution.files.get(request.path_params["fid"])
        return Response(data) if data is not None else self._problem(404, "arquivo não encontrado")


class LocalConformanceHost:
    """``ConformanceHost`` over ``LocalHost``: start, optionally cancel, and wait for the end."""

    def __init__(self, host: LocalHost, host_url: str, client: LocalPluginClient, manifest: Dict[str, Any]) -> None:
        self.host, self.host_url, self.client = host, host_url, client
        self.manifest = Manifest.model_validate(manifest)

    async def run(self, artifact_type: str, artifact: Dict[str, Any], input: Dict[str, Any], *,
                  cancel_after_seconds: Optional[float] = None, timeout_seconds: float = 60.0) -> ConformanceRun:
        declared = self.manifest.artifact_type(artifact_type)
        execution = self.host.create(declared.result_schema if declared else {})
        headers = {HEADER_HOST_URL: self.host_url, HEADER_HOST_TOKEN: self.host.token(execution.id)}
        domain = self.manifest.mcp.domain
        outcome = await self.client.call_tool(tool_name(domain, "execute"), {
            "execution_id": execution.id, "artifact_type": artifact_type, "artifact": artifact, "input": input,
            "run_version": "draft"}, extra_headers=headers)
        accepted = outcome.ok
        try:
            ExecuteResult.model_validate(outcome.structured or {})
        except ValidationError:
            accepted = False
        if not accepted:
            execution.move("failed")
            return ConformanceRun(execution_id=execution.id, accepted=False, accept_seconds=outcome.elapsed_seconds,
                                  accept_error=outcome.error or "o plugin não aceitou", status="failed",
                                  transitions=list(execution.history))
        if cancel_after_seconds is not None:
            await asyncio.sleep(cancel_after_seconds)
            execution.cancel_requested = True
            await self.client.call_tool(tool_name(domain, "cancel"), {"execution_id": execution.id})
        deadline = time.monotonic() + timeout_seconds
        while execution.status not in FINAL_STATES and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        return ConformanceRun(
            execution_id=execution.id, accepted=True, accept_seconds=outcome.elapsed_seconds,
            status=execution.status if execution.status in FINAL_STATES else None, transitions=list(execution.history),
            result=execution.result, error=execution.error, events=list(execution.events),
            rejected_calls=list(execution.rejected), heartbeat_count=execution.heartbeats)
