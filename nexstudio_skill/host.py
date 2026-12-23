# -*- coding: utf-8 -*-
"""
nexstudio_skill/host.py - Client of the nexStudio host API, used by the plugin during one execution.

nexStudio creates every execution and keeps its state; the plugin only reports through
``<host>/api/skills/host/v1/executions/{id}``: events (numbered from 1, without gaps), heartbeats, files and the final
outcome. The host token arrives in the ``X-Host-Token`` header of ``<domain>_execute`` and is renewed by the heartbeat.
"""
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx

from .contract.execution import ExecutionError, ExecutionEvent, FinishRequest, HeartbeatResponse, Usage

HOST_PREFIX = "/api/skills/host/v1/executions"
TIMEOUT_SECONDS = 15.0


class HostError(Exception):
    """The host API refused a call (the message carries the reason and how to fix it)."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


def utc_now() -> str:
    """Current instant in the event format (ISO-8601 UTC, ``Z``)."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class HostClient:
    """Reports one execution to nexStudio. Not thread-safe: one instance per execution, used by one task."""

    def __init__(self, host_url: str, host_token: str, execution_id: str,
                 http: Optional[httpx.AsyncClient] = None) -> None:
        if not host_url or not host_token:
            raise ValueError("faltam X-Host-Url ou X-Host-Token na chamada de execute")
        self.base = f"{host_url.rstrip('/')}{HOST_PREFIX}/{execution_id}"
        self.token = host_token
        self.execution_id = execution_id
        self.last_seq = 0
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        self._owns_http = http is None

    async def close(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = await self._http.request(method, f"{self.base}{path}",
                                            headers={"Authorization": f"Bearer {self.token}"}, **kwargs)
        if response.status_code >= 400:
            try:
                detail = str(response.json().get("detail"))
            except ValueError:
                detail = response.text[:500]
            raise HostError(response.status_code, detail)
        return response

    async def emit(self, type: str, message: str = "", *, step: str, level: str = "info",
                   data: Optional[Dict[str, Any]] = None) -> int:
        """
        Append one event to the execution history.

        @pattern Event Sourcing (append-only)
        @governedBy docs/skills/EXECUCAO.md
        @preExecution ``type`` of the contract; ``data`` up to 16 KB (bigger content goes as a file).
        @postExecution Event stored with the next ``seq``; raises ``HostError`` when refused.
        """
        event = ExecutionEvent(seq=self.last_seq + 1, timestamp=utc_now(), level=level, step=step,  # type: ignore[arg-type]
                               type=type, message=message, data=data or {})  # type: ignore[arg-type]
        await self._call("POST", "/events", json={"events": [event.model_dump()]})
        self.last_seq = event.seq
        return event.seq

    async def heartbeat(self) -> HeartbeatResponse:
        """Tell nexStudio the run is alive; keeps the renewed token and reports a requested cancellation."""
        answer = HeartbeatResponse.model_validate((await self._call("POST", "/heartbeat")).json())
        if answer.host_token:
            self.token = answer.host_token
        return answer

    async def finish(self, status: str, *, result: Optional[Dict[str, Any]] = None,
                     error: Optional[ExecutionError] = None, usage: Optional[Usage] = None) -> None:
        """End the run with ``succeeded``, ``failed`` (with ``error``) or ``cancelled``."""
        body = FinishRequest(status=status, result=result, error=error, usage=usage)  # type: ignore[arg-type]
        await self._call("POST", "/finish", json=body.model_dump(exclude_none=True))

    async def upload_file(self, filename: str, data: bytes, mime_type: str = "application/octet-stream") -> Dict[str, Any]:
        """Store a file of the run (at most 25 MB); returns the stored file (``id``, ``size_bytes``, ...)."""
        response = await self._call("POST", "/files", params={"filename": filename, "mime_type": mime_type},
                                    content=data)
        return response.json()

    async def read_file(self, file_id: str) -> bytes:
        """Read back a file stored by this run."""
        return (await self._call("GET", f"/files/{file_id}")).content
