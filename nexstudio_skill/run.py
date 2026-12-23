# -*- coding: utf-8 -*-
"""
nexstudio_skill/run.py - One execution of the plugin, as the developer's executor sees it.

The executor receives a ``Run`` and returns the result (a dict that follows the ``result_schema`` of the artifact
type). Everything else is done by the SDK: first heartbeat, heartbeats every ``heartbeat_seconds``, cancellation (from
``<domain>_cancel`` or from the heartbeat answer), the final ``finish`` and the AI usage. To fail with a structured
error, raise ``SkillFailure(code, what, why, fix)``; an unexpected exception ends the run as ``UNEXPECTED_ERROR``.
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Optional

from .auth import CallContext
from .contract.execution import ExecutionError, Usage
from .host import HostClient, HostError

log = logging.getLogger("nexstudio_skill")


class SkillFailure(Exception):
    """Structured failure of a run: what failed, why, and how to fix it."""

    def __init__(self, code: str, what: str, why: str, fix: str) -> None:
        super().__init__(f"{code}: {what}")
        self.error = ExecutionError(code=code, what=what, why=why, fix=fix)


class Cancelled(Exception):
    """Raised inside the executor when nexStudio asked to stop (``run.check_cancelled()`` or ``run.sleep``)."""


class Run:
    """Context of one execution given to the executor."""

    def __init__(self, *, execution_id: str, artifact_type: str, artifact: Dict[str, Any], input: Dict[str, Any],
                 run_version: str, call: CallContext, host: HostClient) -> None:
        self.execution_id = execution_id
        self.artifact_type = artifact_type
        self.artifact = artifact
        self.input = input
        self.run_version = run_version
        self.call = call
        self.host = host
        self._cancel = asyncio.Event()
        self._usage: Optional[Usage] = None
        self._step = "run"

    @property
    def cancelled(self) -> bool:
        """True once nexStudio asked to cancel."""
        return self._cancel.is_set()

    def request_cancel(self) -> None:
        self._cancel.set()

    def check_cancelled(self) -> None:
        """Raise ``Cancelled`` when a cancellation was requested (call it between units of work)."""
        if self._cancel.is_set():
            raise Cancelled()

    async def sleep(self, seconds: float) -> None:
        """Wait, waking up at once (with ``Cancelled``) if nexStudio cancels."""
        try:
            await asyncio.wait_for(self._cancel.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            return
        raise Cancelled()

    @asynccontextmanager
    async def step(self, name: str, message: str = "") -> AsyncIterator[None]:
        """Wrap a unit of work: ``step_started`` before, ``step_finished`` after (only when it ends well)."""
        previous, self._step = self._step, name
        await self.host.emit("step_started", message or name, step=name)
        try:
            yield
        finally:
            self._step = previous
        await self.host.emit("step_finished", message or name, step=name)

    async def log(self, message: str, *, level: str = "info", data: Optional[Dict[str, Any]] = None) -> None:
        """Add a message to the history of the current step."""
        await self.host.emit("message", message, step=self._step, level=level, data=data)

    async def save_file(self, filename: str, data: bytes, mime_type: str = "application/octet-stream") -> Dict[str, Any]:
        """Store a file of the run and record a ``file_created`` event pointing to it."""
        stored = await self.host.upload_file(filename, data, mime_type)
        await self.host.emit("file_created", filename, step=self._step,
                             data={"file_id": stored["id"], "filename": filename})
        return stored

    def add_usage(self, model: str, prompt_tokens: int, completion_tokens: int, cost_usd: Optional[float] = None) -> None:
        """Accumulate AI usage; sent with ``finish`` and recorded in the platform cost log."""
        current = self._usage or Usage(model=model)
        self._usage = Usage(model=model or current.model, prompt_tokens=current.prompt_tokens + prompt_tokens,
                            completion_tokens=current.completion_tokens + completion_tokens,
                            cost_usd=(current.cost_usd or 0) + cost_usd if cost_usd is not None else current.cost_usd)

    @property
    def usage(self) -> Optional[Usage]:
        return self._usage


Executor = Callable[[Run], Awaitable[Dict[str, Any]]]

UNEXPECTED = ExecutionError(code="UNEXPECTED_ERROR", what="A execução parou com um erro inesperado.",
                            why="O plugin encontrou uma situação que não tratou.",
                            fix="Procure o id da execução no log do plugin e corrija o tratamento desse caso.")


async def _beat(run: Run, every: float) -> None:
    while True:
        await asyncio.sleep(every)
        try:
            answer = await run.host.heartbeat()
        except HostError as exc:
            log.warning("sinal de vida recusado na execução %s: %s", run.execution_id, exc)
            if exc.status in (401, 403, 404, 409):
                run.request_cancel()
                return
            continue
        except Exception as exc:  # noqa: BLE001 - network hiccup: try again on the next beat
            log.warning("sinal de vida falhou na execução %s: %s", run.execution_id, exc)
            continue
        if answer.cancel_requested or answer.status in ("cancelled", "expired", "failed", "succeeded"):
            run.request_cancel()


async def drive(run: Run, executor: Executor, heartbeat_seconds: int) -> None:
    """
    Run the executor and report the whole execution to nexStudio.

    @pattern Template Method
    @governedBy docs/skills/EXECUCAO.md
    @preExecution ``run.host`` has the host token of ``<domain>_execute``.
    @postExecution Exactly one ``finish`` (succeeded, failed or cancelled) unless the host became unreachable.
    """
    beats: Optional[asyncio.Task] = None
    try:
        first = await run.host.heartbeat()  # moves the run to 'running'
        if first.cancel_requested:
            run.request_cancel()
        beats = asyncio.create_task(_beat(run, max(1.0, heartbeat_seconds / 2)))
        try:
            run.check_cancelled()
            result = await executor(run)
            if run.cancelled:
                raise Cancelled()
        except Cancelled:
            await run.host.finish("cancelled", usage=run.usage)
        except SkillFailure as failure:
            await run.host.finish("failed", error=failure.error, usage=run.usage)
        except HostError:
            raise
        except Exception:  # noqa: BLE001 - any bug of the executor becomes a structured failure
            log.exception("execução %s falhou com erro inesperado", run.execution_id)
            await run.host.finish("failed", error=UNEXPECTED, usage=run.usage)
        else:
            await run.host.finish("succeeded", result=result, usage=run.usage)
    except HostError as exc:
        log.error("o nexStudio recusou o relato da execução %s: %s", run.execution_id, exc)
    except Exception:  # noqa: BLE001 - host unreachable: nexStudio will expire the run
        log.exception("não foi possível relatar a execução %s ao nexStudio", run.execution_id)
    finally:
        if beats is not None:
            beats.cancel()
        await run.host.close()
