# -*- coding: utf-8 -*-
"""
libs/skill_contract/execution.py - Execution contract: states, events, errors and the host API payloads.

nexStudio creates every execution and owns its state. The plugin only reports, through the host API, the events of
the run (append-only, numbered from 1 without gaps), heartbeats and the final outcome. The host refuses anything
outside this contract, so every skill keeps the same execution history format.
"""
from typing import Any, Dict, FrozenSet, List, Literal, Optional, Tuple

from pydantic import Field, field_validator, model_validator

from .common import ContractModel, json_size

ExecutionStatus = Literal["queued", "running", "succeeded", "failed", "cancelled", "expired"]
FinishStatus = Literal["succeeded", "failed", "cancelled"]
RunVersion = Literal["draft", "published"]
Trigger = Literal["ui", "coach", "schedule", "api", "skill", "conformance", "event"]
EventLevel = Literal["info", "warning", "error"]
EventType = Literal["step_started", "step_finished", "message", "tool_call", "file_created", "cost"]

FINAL_STATES: FrozenSet[str] = frozenset({"succeeded", "failed", "cancelled", "expired"})

TRANSITIONS: Dict[str, FrozenSet[str]] = {
    "queued": frozenset({"running", "cancelled", "expired", "failed"}),
    "running": frozenset({"succeeded", "failed", "cancelled", "expired"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
    "expired": frozenset(),
}

MAX_EVENTS_PER_EXECUTION = 5000
MAX_EVENTS_PER_BATCH = 100
MAX_EVENT_DATA_BYTES = 16 * 1024
MAX_RESULT_BYTES = 256 * 1024
MAX_DURATION_SECONDS = 3600
ACCEPT_DEADLINE_SECONDS = 5.0

ERROR_CODE_PATTERN = r"^[A-Z][A-Z0-9_]{2,63}$"


def can_transition(current: str, target: str) -> bool:
    """
    Tell whether an execution may move from ``current`` to ``target``.

    @pattern State Machine
    @governedBy docs/skills/PLANO.md#43-execução
    @preExecution Status names of ``ExecutionStatus``.
    @postExecution False for unknown names and for any move out of a final state.
    """
    return target in TRANSITIONS.get(current, frozenset())


class ExecutionError(ContractModel):
    """Structured failure: what failed, why, and how to fix it (RFC 7807 spirit)."""

    code: str = Field(pattern=ERROR_CODE_PATTERN, description="Stable error code, e.g. INVOICE_UNREADABLE.")
    what: str = Field(min_length=1, max_length=500, description="What failed.")
    why: str = Field(min_length=1, max_length=1000, description="Why it failed.")
    fix: str = Field(min_length=1, max_length=1000, description="How to fix it.")


class ExecutionEvent(ContractModel):
    """One entry of the execution history, as sent by the plugin."""

    seq: int = Field(ge=1, description="Sequence number, starting at 1, without gaps.")
    timestamp: str = Field(min_length=20, max_length=40, description="ISO-8601 UTC instant.")
    level: EventLevel = "info"
    step: str = Field(min_length=1, max_length=64, description="Step of the run this event belongs to.")
    type: EventType
    message: str = Field(default="", max_length=2000)
    data: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("data")
    @classmethod
    def _data_size(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        if json_size(value) > MAX_EVENT_DATA_BYTES:
            raise ValueError(f"'data' passa de {MAX_EVENT_DATA_BYTES} bytes; grave o conteúdo grande como arquivo")
        return value

    @field_validator("timestamp")
    @classmethod
    def _utc(cls, value: str) -> str:
        if not (value.endswith("Z") or value.endswith("+00:00")):
            raise ValueError("'timestamp' precisa estar em UTC (terminar em 'Z' ou '+00:00')")
        return value


class EventBatch(ContractModel):
    """Body of ``POST /api/skills/host/v1/executions/{id}/events``."""

    events: List[ExecutionEvent] = Field(min_length=1, max_length=MAX_EVENTS_PER_BATCH)


class Usage(ContractModel):
    """AI usage of the run, recorded in the platform cost log."""

    model: str = Field(default="", max_length=120)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cost_usd: Optional[float] = Field(default=None, ge=0)


class FinishRequest(ContractModel):
    """Body of ``POST /api/skills/host/v1/executions/{id}/finish``."""

    status: FinishStatus
    result: Optional[Dict[str, Any]] = None
    error: Optional[ExecutionError] = None
    usage: Optional[Usage] = None

    @model_validator(mode="after")
    def _coherent(self) -> "FinishRequest":
        if self.status == "failed" and self.error is None:
            raise ValueError("execução com falha precisa de 'error' (code, what, why, fix)")
        if self.status == "succeeded" and self.error is not None:
            raise ValueError("execução com sucesso não leva 'error'")
        if self.result is not None and json_size(self.result) > MAX_RESULT_BYTES:
            raise ValueError(f"'result' passa de {MAX_RESULT_BYTES} bytes; grave o conteúdo grande como arquivo")
        return self


class HeartbeatResponse(ContractModel):
    """Answer of ``POST /api/skills/host/v1/executions/{id}/heartbeat``."""

    status: ExecutionStatus
    cancel_requested: bool
    host_token: Optional[str] = None


class FileRequest(ContractModel):
    """Body of ``POST /api/skills/host/v1/executions/{id}/files``."""

    filename: str = Field(min_length=1, max_length=200, pattern=r"^[^/\\]+$")
    mime_type: str = Field(min_length=3, max_length=120)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EventSequenceError(ValueError):
    """Events out of order or with a gap."""


def accept_events(last_seq: int, events: List[ExecutionEvent]) -> Tuple[List[ExecutionEvent], int]:
    """
    Decide which events of a batch are new, given the last stored sequence number.

    @pattern Idempotent Receiver
    @governedBy docs/skills/PLANO.md#72-api-de-hospedagem
    @preExecution ``last_seq`` is the highest stored ``seq`` (0 when none).
    @postExecution ``(new_events, ignored_duplicates)``; raises ``EventSequenceError`` on a gap or disorder.
    """
    new: List[ExecutionEvent] = []
    duplicates = 0
    expected = last_seq + 1
    for event in sorted(events, key=lambda e: e.seq):
        if event.seq <= last_seq:
            duplicates += 1
            continue
        if event.seq != expected:
            raise EventSequenceError(
                f"evento {event.seq} chegou antes do {expected}. Como corrigir: envie os eventos em ordem, "
                "numerados a partir de 1, sem pular números."
            )
        new.append(event)
        expected += 1
    if last_seq + len(new) > MAX_EVENTS_PER_EXECUTION:
        raise EventSequenceError(
            f"a execução passaria de {MAX_EVENTS_PER_EXECUTION} eventos. Como corrigir: agrupe mensagens ou "
            "grave o detalhe como arquivo."
        )
    return new, duplicates
