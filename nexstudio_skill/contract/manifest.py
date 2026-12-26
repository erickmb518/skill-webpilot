# -*- coding: utf-8 -*-
"""
libs/skill_contract/manifest.py - Manifest of a skill plugin, served at ``/.well-known/nexstudio-skill.json``.

The manifest is the single source of what the plugin is: identity, MCP endpoint and domain, the artifact types it
builds (each with its JSON Schemas, execution limits and declarative screens), where its documentation lives and the
acceptance scenarios the installer runs. Models here check shape only; the rules (label length, forbidden terms,
acceptance coverage, screen sources) are validation checks, so the report can list every problem at once.
"""
from typing import Any, Dict, List, Literal, Optional

from pydantic import ConfigDict, Field, field_validator, model_validator

from .common import ContractModel, LocalizedText
from .execution import MAX_DURATION_SECONDS, EventType
from .screen import Layout

MANIFEST_PATH = "/.well-known/nexstudio-skill.json"

SKILL_ID_PATTERN = r"^[a-z][a-z0-9-]{2,31}$"
DOMAIN_PATTERN = r"^[a-z][a-z0-9]{2,15}$"
ARTIFACT_TYPE_PATTERN = r"^[a-z][a-z0-9_]{1,31}$"
SEMVER_PATTERN = r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$"


def _relative_path(value: str) -> str:
    if value.startswith("/") or "\\" in value or ".." in value.split("/") or "://" in value:
        raise ValueError(f"'{value}' precisa ser um caminho relativo ao endereço do plugin, sem '..'")
    return value


class Publisher(ContractModel):
    """Who builds and supports the plugin."""

    name: str = Field(min_length=1, max_length=120)
    contact: str = Field(min_length=3, max_length=200)


class McpInfo(ContractModel):
    """Where the plugin MCP server lives and the prefix of its tools."""

    path: str = Field(default="/mcp", pattern=r"^/[A-Za-z0-9/_-]*$")
    domain: str = Field(pattern=DOMAIN_PATTERN, description="Tool prefix: '<domain>_<action>'.")


class ExecutionLimits(ContractModel):
    """How long a run may take and how often the plugin proves it is alive."""

    max_duration_seconds: int = Field(default=600, ge=1, le=MAX_DURATION_SECONDS)
    heartbeat_seconds: int = Field(default=30, ge=5, le=300)
    cancellable: bool = True


class Screens(ContractModel):
    """Declarative screens of an artifact type."""

    editor: Layout
    test_input: Layout = Field(default_factory=Layout)
    result: Layout = Field(default_factory=Layout)


NODE_TYPE_PATTERN = r"^[a-z][a-z0-9_]{1,31}$"
PORT_PATTERN = r"^[a-z][a-z0-9_]{0,31}$"
NodeCategory = Literal["trigger", "logic", "action", "code"]


class Port(ContractModel):
    """An input or output of a node of the diagram. ``max_edges`` limits how many links it takes (none: no limit)."""

    name: str = Field(pattern=PORT_PATTERN)
    label: Optional[LocalizedText] = None
    max_edges: Optional[int] = Field(default=None, ge=1, le=100)


class OutputsWhen(ContractModel):
    """Outputs that depend on a field of the node: ``source`` (``node.config.*``) value -> ports. Other values keep
    the static ``outputs``."""

    source: str = Field(pattern=r"^node\.config\.[A-Za-z0-9_.]+$")
    cases: Dict[str, List[Port]] = Field(min_length=1, max_length=20)


class DynamicOutputs(ContractModel):
    """One more output per item of a list of the node (a ``switch`` case): the port name is the item's ``key``."""

    source: str = Field(pattern=r"^node\.config\.[A-Za-z0-9_.]+$")
    key: str = Field(pattern=r"^[A-Za-z0-9_]{1,32}$")
    when: Optional[Dict[str, Any]] = Field(default=None, description="Only when {source, equals} holds (optional).")


class NodeType(ContractModel):
    """
    A kind of node of the ``flow`` diagram. The node is stored as ``{id, type, label?, position?, config}``; ``form``
    edits it (sources under ``node.``) and ``config_schema`` describes ``config`` (defaults fill a new node).
    """

    type: str = Field(pattern=NODE_TYPE_PATTERN)
    label: LocalizedText
    description: Optional[LocalizedText] = None
    icon: str = Field(pattern=r"^[a-z0-9-]{2,40}$", description="Lucide icon name, e.g. 'git-branch'.")
    category: NodeCategory
    inputs: List[Port] = Field(default_factory=lambda: [Port(name="in")], max_length=4)
    outputs: List[Port] = Field(default_factory=lambda: [Port(name="out")], max_length=20)
    outputs_when: Optional[OutputsWhen] = None
    dynamic_outputs: Optional[DynamicOutputs] = None
    max_instances: Optional[int] = Field(default=None, ge=1, le=100)
    config_schema: Dict[str, Any] = Field(default_factory=lambda: {"type": "object"})
    form: Layout = Field(default_factory=Layout)

    @model_validator(mode="after")
    def _ports(self) -> "NodeType":
        for side, ports in (("inputs", self.inputs), ("outputs", self.outputs)):
            names = [p.name for p in ports]
            if len(names) != len(set(names)):
                raise ValueError(f"o nó '{self.type}' repete nome de porta em '{side}'")
        if self.category == "trigger" and self.inputs:
            raise ValueError(f"o nó '{self.type}' é gatilho e não pode ter entradas")
        return self


class ArtifactType(ContractModel):
    """A kind of artifact the plugin builds (a reader, a campaign, a robot...)."""

    type: str = Field(pattern=ARTIFACT_TYPE_PATTERN)
    label: LocalizedText
    schema_: Dict[str, Any] = Field(alias="schema", description="JSON Schema of the artifact (closed object).")
    input_schema: Dict[str, Any] = Field(default_factory=lambda: {"type": "object", "additionalProperties": False})
    result_schema: Dict[str, Any] = Field(default_factory=lambda: {"type": "object"})
    list_fields: List[str] = Field(default_factory=list, max_length=6)
    execution: ExecutionLimits = Field(default_factory=ExecutionLimits)
    screens: Screens
    node_types: List[NodeType] = Field(default_factory=list, max_length=40,
                                       description="Kinds of node of the 'flow' diagram (contract 1.2).")
    node_test_tool: Optional[str] = Field(default=None, max_length=64,
                                          description="Own read/draft tool that runs one node: {node, trigger?}.")
    trigger_tool: Optional[str] = Field(
        default=None, max_length=64,
        description="Contract 1.3. Own read tool that says which Hub events start a published artifact: "
                    "{artifact_type, artifact} -> {triggers: [{system, topic}]}. nexStudio subscribes and runs the "
                    "published content with input {event} when one arrives.")

    @model_validator(mode="after")
    def _node_types_unique(self) -> "ArtifactType":
        names = [n.type for n in self.node_types]
        if len(names) != len(set(names)):
            raise ValueError(f"o tipo '{self.type}' repete 'node_types'")
        return self

    model_config = ConfigDict(extra="forbid", validate_by_name=True, validate_by_alias=True)


class Docs(ContractModel):
    """Documentation the plugin must serve, as paths relative to its base address."""

    overview: str
    mcp_manual: str
    coach_guide: str
    errors: str
    changelog: str

    @field_validator("*")
    @classmethod
    def _relative(cls, value: str) -> str:
        return _relative_path(value)


class AcceptanceExpect(ContractModel):
    """What an acceptance scenario must produce."""

    status: Literal["succeeded", "failed", "cancelled"]
    result_contains: Dict[str, Any] = Field(default_factory=dict)
    error_code: Optional[str] = None
    event_types: List[EventType] = Field(default_factory=list)


class AcceptanceScenario(ContractModel):
    """A run the installer performs to prove the plugin does what it promises."""

    id: str = Field(pattern=r"^[a-z][a-z0-9-]{1,47}$")
    artifact_type: str
    artifact: Dict[str, Any]
    input: Dict[str, Any] = Field(default_factory=dict)
    cancel_after_seconds: Optional[float] = Field(default=None, gt=0, le=60)
    expect: AcceptanceExpect

    @model_validator(mode="after")
    def _cancel_coherent(self) -> "AcceptanceScenario":
        if (self.expect.status == "cancelled") != (self.cancel_after_seconds is not None):
            raise ValueError("cenário de cancelamento precisa de 'cancel_after_seconds' (e só ele)")
        return self


class CustomPanel(ContractModel):
    """A plugin-served panel, drawn isolated inside a grid cell. Needs a justification."""

    id: str = Field(pattern=r"^[a-z][a-z0-9-]{1,31}$")
    path: str
    justification: str = Field(min_length=20, max_length=500)

    @field_validator("path")
    @classmethod
    def _relative(cls, value: str) -> str:
        return _relative_path(value.lstrip("/"))


class UserSecret(ContractModel):
    """
    A key each person registers for herself before using the skill (contract 1.4), e.g. her own AI provider key.

    nexStudio asks for it the first time the person needs it, keeps it encrypted per person and sends it only on that
    person's calls (header ``X-User-Secrets``). The plugin reads it from the call context and never stores it.
    """

    name: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,63}$", description="Name the plugin reads, e.g. GOOGLE_API_KEY.")
    label: LocalizedText
    description: LocalizedText
    help_url: Optional[str] = Field(default=None, pattern=r"^https://[^\s]{3,300}$",
                                    description="Where the person creates the key (https).")
    required: bool = Field(default=True, description="Without it nexStudio asks before running or opening a panel.")


class Companion(ContractModel):
    """
    A program the person installs next to the skill (contract 1.6), e.g. a browser extension that uses it.

    nexStudio shows it on the skill screen with a download link and its own install steps for the ``kind``; the plugin
    gives only plain text and an https address, never instructions as HTML.
    """

    id: str = Field(pattern=r"^[a-z][a-z0-9-]{1,31}$")
    kind: Literal["browser_extension"] = Field(description="What it is; decides the install steps nexStudio shows.")
    name: LocalizedText
    description: LocalizedText
    version: str = Field(pattern=SEMVER_PATTERN)
    download_url: str = Field(pattern=r"^https://[^\s]{3,300}$", description="Zip with the program (https).")
    browsers: List[Literal["chrome", "edge"]] = Field(min_length=1, max_length=2)
    help_url: Optional[str] = Field(default=None, pattern=r"^https://[^\s]{3,300}$",
                                    description="Page with more about the program (https).")


class CoachSuggestion(ContractModel):
    """
    A button the Coach shows in an empty conversation on the skill screens (contract 1.7), e.g. "Automatizar Rotina".

    Plain text only: nexStudio sends it to the Coach as screen data; clicking sends ``prompt`` as the person's message.
    """

    label: LocalizedText
    prompt: LocalizedText

    @model_validator(mode="after")
    def _sizes(self) -> "CoachSuggestion":
        if any(len(text) > 60 for text in self.label.values()):
            raise ValueError("'coach_suggestions.label' passa de 60 caracteres")
        if any(len(text) > 500 for text in self.prompt.values()):
            raise ValueError("'coach_suggestions.prompt' passa de 500 caracteres")
        return self


class Manifest(ContractModel):
    """The whole manifest."""

    contract_version: str
    id: str = Field(pattern=SKILL_ID_PATTERN)
    version: str = Field(pattern=SEMVER_PATTERN)
    name: LocalizedText
    description: LocalizedText
    icon: str = Field(pattern=r"^pi-[a-z0-9-]+$", description="PrimeIcons name, e.g. 'pi-file'.")
    publisher: Publisher
    mcp: McpInfo
    artifact_types: List[ArtifactType] = Field(min_length=1, max_length=20)
    docs: Docs
    acceptance: List[AcceptanceScenario] = Field(min_length=1, max_length=50)
    custom_panels: List[CustomPanel] = Field(default_factory=list, max_length=10)
    user_secrets: List[UserSecret] = Field(default_factory=list, max_length=5,
                                           description="Contract 1.4. Keys each person registers for herself.")
    platform_model: bool = Field(default=False, description="Contract 1.5. The plugin asks nexStudio to run AI models "
                                 "with the platform's own credentials (headers X-Model-Url and X-Model-Token on calls "
                                 "made for a person); the cost goes to the company, under the skill.")
    companions: List[Companion] = Field(default_factory=list, max_length=3,
                                        description="Contract 1.6. Programs installed next to the skill, such as a "
                                        "browser extension, shown with download and install steps.")
    coach_suggestions: List[CoachSuggestion] = Field(default_factory=list, max_length=3,
                                                     description="Contract 1.7. Buttons the Coach offers in an empty "
                                                     "conversation on the skill screens.")

    @model_validator(mode="after")
    def _references(self) -> "Manifest":
        types = [a.type for a in self.artifact_types]
        if len(types) != len(set(types)):
            raise ValueError("há 'artifact_types' com o mesmo 'type'")
        ids = [s.id for s in self.acceptance]
        if len(ids) != len(set(ids)):
            raise ValueError("há cenários de aceite com o mesmo 'id'")
        for scenario in self.acceptance:
            if scenario.artifact_type not in types:
                raise ValueError(f"o cenário '{scenario.id}' usa o tipo '{scenario.artifact_type}', que não existe")
        panels = [p.id for p in self.custom_panels]
        secrets = [s.name for s in self.user_secrets]
        if len(secrets) != len(set(secrets)):
            raise ValueError("nomes de 'user_secrets' repetidos")
        companions = [c.id for c in self.companions]
        if len(companions) != len(set(companions)):
            raise ValueError("há 'companions' com o mesmo 'id'")
        if len(panels) != len(set(panels)):
            raise ValueError("há 'custom_panels' com o mesmo 'id'")
        return self

    def artifact_type(self, type_: str) -> Optional[ArtifactType]:
        """The artifact type named ``type_``, if declared."""
        return next((a for a in self.artifact_types if a.type == type_), None)
