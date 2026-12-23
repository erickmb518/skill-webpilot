# -*- coding: utf-8 -*-
"""
libs/skill_contract - Contract between nexStudio and skill plugins (external services).

Pure package: depends only on ``pydantic``, ``jsonschema`` and the standard library, so the plugin SDK ships a copy of
it unchanged and the plugin's CI validates exactly what the nexStudio installer requires. Guides: ``docs/skills/``.
"""
from .execution import (
    FINAL_STATES, EventBatch, ExecutionError, ExecutionEvent, FinishRequest, HeartbeatResponse, can_transition,
)
from .manifest import MANIFEST_PATH, Manifest
from .screen import COMPONENTS, Layout
from .tools import INTERNAL_TAG, REQUIRED_TOOLS, SCOPE_META_KEY, ToolInfo
from .version import CONTRACT_VERSION, is_compatible

__all__ = [
    "COMPONENTS", "CONTRACT_VERSION", "EventBatch", "ExecutionError", "ExecutionEvent", "FINAL_STATES",
    "FinishRequest", "HeartbeatResponse", "INTERNAL_TAG", "Layout", "MANIFEST_PATH", "Manifest", "REQUIRED_TOOLS",
    "SCOPE_META_KEY", "ToolInfo", "can_transition", "is_compatible",
]
