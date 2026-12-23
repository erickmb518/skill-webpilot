# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation - Validation shared by the nexStudio installer and the plugin SDK.
"""
from .protocols import (
    ConformanceHost, ConformanceRun, PluginClient, TokenVariant, ToolCallOutcome,
)
from .report import CHECK_IDS, GROUPS, CheckResult, Report, guide_anchor
from .runner import validate_plugin

__all__ = [
    "CHECK_IDS", "GROUPS", "CheckResult", "ConformanceHost", "ConformanceRun", "PluginClient", "Report",
    "TokenVariant", "ToolCallOutcome", "guide_anchor", "validate_plugin",
]
