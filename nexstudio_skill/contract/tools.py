# -*- coding: utf-8 -*-
"""
libs/skill_contract/tools.py - MCP tool contract of a skill plugin.

Every tool is named ``<domain>_<snake_case>``, declares exactly one scope in ``_meta["nexstudio/scope"]``, describes
itself and each parameter, has a closed input schema and never receives the caller's identity as an argument
(company, user and role travel in the signed call token). Four tools are mandatory: ``status``, ``validate``,
``execute`` and ``cancel``.
"""
import re
from typing import Any, Dict, List, Literal, Optional

from pydantic import Field

from .common import ContractModel
from .execution import RunVersion

Scope = Literal["read", "draft", "production"]
SCOPES = ("read", "draft", "production")

SCOPE_META_KEY = "nexstudio/scope"
EVENTS_META_KEY = "nexstudio/events"

# Internal nexStudio tags (``docs/mcp/PADRAO.md``) for each contract scope.
INTERNAL_TAG: Dict[str, str] = {"read": "leitura", "draft": "rascunho", "production": "producao"}

REQUIRED_TOOLS: Dict[str, str] = {
    "status": "read",
    "validate": "read",
    "execute": "production",
    "cancel": "production",
}

IDENTITY_ARGS = frozenset({
    "tenant", "tenant_id", "tenantid", "company", "company_id", "empresa", "empresa_id",
    "user", "user_id", "userid", "usuario", "role", "papel",
})

HEADER_TENANT = "X-Tenant-Id"
HEADER_CORRELATION = "X-Correlation-Id"
HEADER_HOST_URL = "X-Host-Url"
HEADER_HOST_TOKEN = "X-Host-Token"
# Contract 1.4: the person's own keys declared in ``user_secrets``, as base64url of a JSON object {NAME: value}. Sent
# only on calls made for that person (tools, executions, panels of hosted plugins); never logged nor stored by plugins.
HEADER_USER_SECRETS = "X-User-Secrets"
# Contract 1.5: when the manifest declares ``platform_model``, calls made for a person also carry where (full URL) and
# with which short token (purpose ``skill_model``) the plugin asks nexStudio to run an AI model with the platform's own
# credentials. The provider key never reaches the plugin.
HEADER_MODEL_URL = "X-Model-Url"
HEADER_MODEL_TOKEN = "X-Model-Token"

_SNAKE_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")


def tool_name(domain: str, action: str) -> str:
    """Full tool name of ``action`` in ``domain`` (``invoice`` + ``status`` -> ``invoice_status``)."""
    return f"{domain}_{action}"


def required_tool_names(domain: str) -> Dict[str, str]:
    """Mandatory tool names of a domain, with the scope each one must declare."""
    return {tool_name(domain, action): scope for action, scope in REQUIRED_TOOLS.items()}


def name_problem(domain: str, name: str) -> Optional[str]:
    """
    Problem with a tool name, or ``None`` when it follows ``<domain>_<snake_case>``.

    @pattern Policy
    @governedBy docs/skills/PLANO.md#42-ferramentas-mcp-do-plugin
    @preExecution Domain declared in the manifest.
    @postExecution Message in Portuguese for the validation report.
    """
    prefix = f"{domain}_"
    if not name.startswith(prefix):
        return f"'{name}' não começa com '{prefix}'"
    if not _SNAKE_RE.match(name) or len(name) > 64:
        return f"'{name}' não está em snake_case minúsculo (até 64 caracteres)"
    return None


class ToolInfo(ContractModel):
    """A tool as listed by the plugin MCP server (``tools/list``)."""

    name: str
    description: str = ""
    input_schema: Dict[str, Any] = Field(default_factory=dict)
    meta: Dict[str, Any] = Field(default_factory=dict)

    @property
    def scope(self) -> Optional[str]:
        """Declared scope, or ``None`` when missing or invalid."""
        value = self.meta.get(SCOPE_META_KEY)
        return value if value in SCOPES else None


class StatusResult(ContractModel):
    """Output of ``<domain>_status``."""

    ok: bool
    version: str
    contract_version: str


class ValidateArgs(ContractModel):
    """Input of ``<domain>_validate``."""

    artifact_type: str
    artifact: Dict[str, Any]


class ValidationIssue(ContractModel):
    """One problem found by ``<domain>_validate``, pointing at the field."""

    path: str = Field(description="Dotted path of the field in the artifact ('' for the whole artifact).")
    code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=500)
    fix: str = Field(min_length=1, max_length=500)
    severity: Literal["error", "warning"] = Field(
        default="error", description="1.2: 'warning' is something still missing; the draft saves, publishing waits.")


class ValidateResult(ContractModel):
    """
    Output of ``<domain>_validate``. ``errors`` refuse the content. ``warnings`` (contract 1.2) are what is still
    missing in a draft being built (a node without its tool): the draft is saved and shows them, publishing is refused
    while there is any.
    """

    valid: bool
    errors: List[ValidationIssue] = Field(default_factory=list)
    warnings: List[ValidationIssue] = Field(default_factory=list)


class ExecuteArgs(ContractModel):
    """Input of ``<domain>_execute``."""

    execution_id: str
    artifact_type: str
    artifact: Dict[str, Any]
    input: Dict[str, Any] = Field(default_factory=dict)
    run_version: RunVersion


class ExecuteResult(ContractModel):
    """Output of ``<domain>_execute``: accepted at once; the work goes on in the background."""

    accepted: Literal[True]


class CancelArgs(ContractModel):
    """Input of ``<domain>_cancel``."""

    execution_id: str


class CancelResult(ContractModel):
    """Output of ``<domain>_cancel``."""

    cancelling: bool


SYSTEM_KEY_PATTERN = r"^[a-z][a-z0-9-]{1,39}$"
EVENT_TOPIC_PATTERN = r"^[a-z][a-z0-9_]{0,30}(\.[a-z][a-z0-9_]{0,30}){1,3}$"
MAX_TRIGGERS = 10


class EventTrigger(ContractModel):
    """One Hub event that starts a published artifact (contract 1.3)."""

    system: str = Field(pattern=SYSTEM_KEY_PATTERN,
                        description="System that publishes the event, as sre_eventos names it (e.g. 'chat').")
    topic: str = Field(pattern=EVENT_TOPIC_PATTERN, description="Topic published on the Hub (e.g. 'contact.created').")


class TriggersResult(ContractModel):
    """
    Output of an artifact type's ``trigger_tool`` (contract 1.3): the events that start the published content.
    An empty list means the artifact runs only when someone asks.
    """

    triggers: List[EventTrigger] = Field(default_factory=list, max_length=MAX_TRIGGERS)
