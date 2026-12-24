# -*- coding: utf-8 -*-
"""
libs/skill_contract/version.py - Version of the nexStudio skill plugin contract.

The contract is versioned as ``MAJOR.MINOR``. A plugin built for the same MAJOR is accepted; a different MAJOR is
refused. MINOR changes only add optional fields or new components, never remove or rename.
"""
import re
from typing import Optional, Tuple

CONTRACT_VERSION = "1.5"

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)$")


def parse_contract_version(value: str) -> Optional[Tuple[int, int]]:
    """
    Parse a ``MAJOR.MINOR`` contract version.

    @pattern Value Object
    @governedBy docs/skills/PLANO.md#4-contrato
    @preExecution Any string.
    @postExecution ``(major, minor)`` or ``None`` when the value is not ``MAJOR.MINOR``.
    """
    match = _VERSION_RE.match((value or "").strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def is_compatible(plugin_version: str, host_version: str = CONTRACT_VERSION) -> bool:
    """
    Tell whether a plugin built for ``plugin_version`` runs on a host that speaks ``host_version``.

    @pattern Policy
    @governedBy docs/skills/PLANO.md#4-contrato
    @preExecution Both values in ``MAJOR.MINOR``.
    @postExecution True only for the same MAJOR and a plugin MINOR not newer than the host's.
    """
    plugin = parse_contract_version(plugin_version)
    host = parse_contract_version(host_version)
    if plugin is None or host is None:
        return False
    return plugin[0] == host[0] and plugin[1] <= host[1]
