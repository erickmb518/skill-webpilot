# -*- coding: utf-8 -*-
"""
tests/test_conformance.py - The official nexStudio installer report passes, and the manifest matches the code.
"""
import json
from pathlib import Path

from app import skill
from nexstudio_skill.testing import all_passed, validate_locally
from webpilot_core.actions import ACTIONS

ROOT = Path(__file__).resolve().parent.parent


def test_official_report_passes_every_check() -> None:
    report = validate_locally(skill)
    failed = [(c.id, c.detail) for c in report.checks if c.status != "passed"]
    assert all_passed(report), f"Falhas no laudo oficial: {failed}"
    assert len(report.checks) >= 41


def test_manifest_actions_match_catalog_and_version_is_in_changelog() -> None:
    manifest = json.loads((ROOT / "nexstudio-skill.json").read_text(encoding="utf-8"))
    routine = manifest["artifact_types"][0]
    assert routine["schema"]["properties"]["steps"]["items"]["properties"]["action"]["enum"] == list(ACTIONS)
    assert f"## {manifest['version']}" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert {s["name"] for s in manifest["user_secrets"]} == {"CAPTCHA", "WEB_PROXY_PASSWORD"}
    assert manifest["platform_model"] is True and manifest["contract_version"] == "1.7"
    assert [s["label"]["pt-BR"] for s in manifest["coach_suggestions"]] == ["Automatizar Rotina", "Montar Login", "Extrair Dados"]
    assert all(not s["required"] for s in manifest["user_secrets"])


def test_hosting_declares_only_the_browser_endpoint() -> None:
    hosting = json.loads((ROOT / "nexstudio-hosting.json").read_text(encoding="utf-8"))
    assert hosting == {"app": "app:skill", "secrets": ["BROWSER_WS_ENDPOINT"]}


def test_every_source_file_stays_under_500_lines() -> None:
    files = [p for p in ROOT.rglob("*.py") if ".venv" not in p.parts and "nexstudio_skill" not in p.parts]
    long = [(str(p.relative_to(ROOT)), n) for p in files if (n := len(p.read_text(encoding="utf-8").splitlines())) > 500]
    assert not long, long
