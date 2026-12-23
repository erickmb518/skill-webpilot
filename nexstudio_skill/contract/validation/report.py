# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/report.py - Validation report of a skill plugin.

Every check has a fixed id (listed in ``CHECK_IDS``) and a guide anchor in ``docs/skills/VALIDACAO.md``. The report is
stored with the installation and shown on the installer screen; installation is only allowed when every check passed.
"""
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import Field

from ..common import ContractModel
from ..version import CONTRACT_VERSION

CheckGroup = Literal["manifest", "connection", "mcp", "docs", "screen", "execution", "acceptance"]
CheckStatus = Literal["passed", "failed", "skipped"]

GROUPS: Tuple[str, ...] = ("manifest", "connection", "mcp", "docs", "screen", "execution", "acceptance")

CHECK_IDS: Dict[str, Tuple[str, ...]] = {
    "manifest": ("manifest.schema", "manifest.contract_version", "manifest.labels", "manifest.acceptance_coverage"),
    "connection": (
        "conn.status_tool", "conn.rejects_no_token", "conn.rejects_wrong_audience",
        "conn.rejects_expired", "conn.rejects_tenant_mismatch",
    ),
    "mcp": (
        "mcp.required_tools", "mcp.names", "mcp.scope", "mcp.descriptions",
        "mcp.closed_schema", "mcp.no_identity_args", "mcp.instructions_refer_existing",
    ),
    "docs": ("docs.present", "docs.tools_covered", "docs.errors_have_fix", "docs.changelog_has_version"),
    "screen": (
        "screen.components", "screen.widths", "screen.sources", "screen.labels",
        "screen.forbidden_terms", "screen.panel_justified", "screen.flow",
    ),
    "execution": (
        "exec.validate_rejects_invalid", "exec.accepts_fast", "exec.states_valid", "exec.events_ordered",
        "exec.failure_formatted", "exec.cancel_works", "exec.heartbeat",
    ),
    "acceptance": (),  # one dynamic check per scenario: "acceptance.<scenario id>"
}

GUIDE_DOC = "docs/skills/VALIDACAO.md"


def guide_anchor(check_id: str) -> str:
    """Anchor of the guide section that explains ``check_id`` (``manifest.schema`` -> ``#manifest-schema``)."""
    base = "acceptance" if check_id.startswith("acceptance.") else check_id
    return f"{GUIDE_DOC}#{base.replace('.', '-').replace('_', '-')}"


def group_of(check_id: str) -> str:
    """Group a check id belongs to."""
    if check_id.startswith("acceptance."):
        return "acceptance"
    for group, ids in CHECK_IDS.items():
        if check_id in ids:
            return group
    raise KeyError(f"checagem desconhecida: {check_id}")


class CheckResult(ContractModel):
    """Outcome of one check."""

    id: str
    group: CheckGroup
    status: CheckStatus
    detail: str = ""
    fix: str = ""
    guide: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "passed"


def passed(check_id: str, detail: str = "") -> CheckResult:
    """A passed check."""
    return CheckResult(id=check_id, group=group_of(check_id), status="passed", detail=detail,  # type: ignore[arg-type]
                       guide=guide_anchor(check_id))


def failed(check_id: str, detail: str, fix: str) -> CheckResult:
    """A failed check, with what failed and how to fix it."""
    return CheckResult(id=check_id, group=group_of(check_id), status="failed", detail=detail,  # type: ignore[arg-type]
                       fix=fix, guide=guide_anchor(check_id))


def skipped(check_id: str, reason: str) -> CheckResult:
    """A check that could not run because an earlier one failed."""
    return CheckResult(id=check_id, group=group_of(check_id), status="skipped", detail=reason,  # type: ignore[arg-type]
                       fix="Corrija primeiro as checagens que falharam antes desta.", guide=guide_anchor(check_id))


def from_problems(check_id: str, problems: List[str], fix: str, ok_detail: str = "") -> CheckResult:
    """Passed when ``problems`` is empty; otherwise failed listing them (at most 20)."""
    if not problems:
        return passed(check_id, ok_detail)
    shown = problems[:20]
    more = f" (e mais {len(problems) - 20})" if len(problems) > 20 else ""
    return failed(check_id, "; ".join(shown) + more, fix)


def skip_group(group: str, reason: str) -> List[CheckResult]:
    """Every fixed check of ``group`` marked as skipped."""
    return [skipped(check_id, reason) for check_id in CHECK_IDS[group]]


class Report(ContractModel):
    """The whole validation report."""

    contract_version: str = CONTRACT_VERSION
    skill_id: Optional[str] = None
    plugin_version: Optional[str] = None
    checks: List[CheckResult] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)

    def failures(self) -> List[CheckResult]:
        """Checks that did not pass (failed or skipped)."""
        return [c for c in self.checks if not c.ok]

    def by_group(self) -> Dict[str, List[CheckResult]]:
        """Checks grouped in the order of ``GROUPS``."""
        grouped: Dict[str, List[CheckResult]] = {g: [] for g in GROUPS}
        for check in self.checks:
            grouped[check.group].append(check)
        return grouped
