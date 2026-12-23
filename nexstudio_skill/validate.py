# -*- coding: utf-8 -*-
"""
nexstudio_skill/validate.py - Command line: run the nexStudio installer report against the plugin.

    python -m nexstudio_skill.validate app:skill

``app:skill`` is ``<module>:<variable>`` of the ``Skill`` object. Exit code 0 when every check passes, 1 otherwise
(use it in the plugin CI). ``--only-problems`` prints only what failed or was skipped.
"""
import argparse
import importlib
import sys
from typing import List, Optional

from .app import Skill
from .testing import all_passed, format_report, validate_locally


def load_skill(target: str) -> Skill:
    """Import ``<module>:<variable>`` and check it is a ``Skill``."""
    module_name, _, attr = target.partition(":")
    skill = getattr(importlib.import_module(module_name), attr or "skill")
    if not isinstance(skill, Skill):
        raise SystemExit(f"{target} não é um nexstudio_skill.Skill")
    return skill


def main(argv: Optional[List[str]] = None) -> int:
    """
    Entry point of ``python -m nexstudio_skill.validate``.

    @pattern Command
    @governedBy docs/skills/VALIDACAO.md
    @preExecution The plugin module imports without side effects beyond creating the ``Skill``.
    @postExecution Report printed; 0 when all checks passed.
    """
    parser = argparse.ArgumentParser(description="Valida o plugin como o instalador do nexStudio.")
    parser.add_argument("target", help="<módulo>:<variável> do objeto Skill, ex.: app:skill")
    parser.add_argument("--only-problems", action="store_true", help="mostra só o que não passou")
    args = parser.parse_args(argv)
    sys.path.insert(0, ".")
    report = validate_locally(load_skill(args.target))
    print(format_report(report, only_problems=args.only_problems))
    return 0 if all_passed(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
