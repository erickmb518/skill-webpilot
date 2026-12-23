# -*- coding: utf-8 -*-
"""
nexstudio_skill - SDK of nexStudio skill plugins.

A plugin is a separate service with its own MCP server. nexStudio owns governance (screens, versions, publishing,
approvals, execution history, database and files); the plugin validates and executes. Start from the template of the
Dev Kit and read ``docs/COMECE_AQUI.md``.

The ``contract`` subpackage is a copy of the nexStudio contract (``libs/skill_contract``) made when the Dev Kit is
built: the checks the plugin runs in its CI are the same the installer runs.
"""
from .auth import CallContext, KeySet, PanelContext, current_call
from .app import Skill
from .contract.tools import ValidationIssue
from .contract.version import CONTRACT_VERSION
from .host import HostClient, HostError
from .run import Cancelled, Run, SkillFailure

__all__ = ["Skill", "Run", "SkillFailure", "Cancelled", "ValidationIssue", "CallContext", "PanelContext", "KeySet",
           "current_call", "HostClient", "HostError", "CONTRACT_VERSION"]
SDK_VERSION = "1.1.0"
