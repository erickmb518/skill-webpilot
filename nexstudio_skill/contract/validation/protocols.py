# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/protocols.py - What the validation needs from the outside world.

The checks are pure: they talk to the plugin through ``PluginClient`` and run executions through ``ConformanceHost``.
nexStudio provides real implementations (signed tokens, host API, database); the plugin SDK provides fakes, so the
plugin's own CI runs exactly the same checks as the installer.
"""
from typing import Any, Dict, List, Literal, Optional, Protocol

from pydantic import Field

from ..common import ContractModel
from ..tools import ToolInfo

TokenVariant = Literal["valid", "none", "wrong_audience", "expired", "tenant_mismatch"]


class ToolCallOutcome(ContractModel):
    """Result of calling one plugin tool."""

    ok: bool
    auth_rejected: bool = False
    structured: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    elapsed_seconds: float = 0.0


class ConformanceRun(ContractModel):
    """Everything observed while the host ran one execution against the plugin."""

    execution_id: str
    accepted: bool
    accept_seconds: float = 0.0
    accept_error: Optional[str] = None
    status: Optional[str] = None  # final status, or None when the run did not end in time
    transitions: List[str] = Field(default_factory=list)  # statuses in the order the host applied them
    result: Optional[Dict[str, Any]] = None
    error: Optional[Dict[str, Any]] = None
    events: List[Dict[str, Any]] = Field(default_factory=list)  # raw events as the plugin sent them
    rejected_calls: List[str] = Field(default_factory=list)  # host API calls refused, with the reason
    heartbeat_count: int = 0


class PluginClient(Protocol):
    """Access to one plugin, as seen by the validation."""

    async def fetch_manifest(self) -> Dict[str, Any]:
        """Raw manifest JSON. Raises on network or format errors."""
        ...

    async def fetch_doc(self, path: str) -> Optional[str]:
        """Text of a documentation file relative to the plugin base address, or None when missing."""
        ...

    async def list_tools(self) -> List[ToolInfo]:
        """Tools listed by the plugin MCP server, with a valid call token."""
        ...

    async def server_instructions(self) -> str:
        """``instructions`` of the plugin MCP server (empty when none)."""
        ...

    async def call_tool(self, name: str, arguments: Dict[str, Any], *, token: TokenVariant = "valid") -> ToolCallOutcome:
        """Call a tool with a valid token or with one of the deliberately bad ones."""
        ...


class ConformanceHost(Protocol):
    """Runs executions the way nexStudio does, recording what happened."""

    async def run(
        self,
        artifact_type: str,
        artifact: Dict[str, Any],
        input: Dict[str, Any],
        *,
        cancel_after_seconds: Optional[float] = None,
        timeout_seconds: float = 60.0,
    ) -> ConformanceRun:
        """Start an execution, optionally cancel it, and wait until it ends or times out."""
        ...
