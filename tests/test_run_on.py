# -*- coding: utf-8 -*-
"""
tests/test_run_on.py - Where a routine runs (options.run_on): validation of extension routines and the server refusal.
"""
import asyncio

import pytest
from nexstudio_skill import SkillFailure

from webpilot_core.runner import execute_routine
from webpilot_core.validation import validate_routine
from tests.fakes import FakeRun, ScriptedBrowser

BASE = {"name": "WhatsApp", "engine": "browser", "start_url": "https://web.whatsapp.com",
        "steps": [{"action": "click", "selector": "text=Conversas"}]}


def codes(artifact):
    return [i.code for i in validate_routine(artifact)]


def test_extension_routine_on_browser_is_valid_and_server_default_unchanged() -> None:
    assert codes({**BASE, "options": {"run_on": "browser_extension", "recorded_with": "nex-navigator"}}) == []
    assert codes({**BASE, "options": {"run_on": "server"}}) == []
    assert codes(BASE) == []


def test_extension_routine_needs_browser_and_no_captcha() -> None:
    http = {**BASE, "engine": "http", "steps": [{"action": "wait", "ms": 10}], "options": {"run_on": "browser_extension"}}
    assert "EXTENSION_NEEDS_BROWSER" in codes(http)
    captcha = {**BASE, "options": {"run_on": "browser_extension"}, "steps": [
        {"action": "solve_captcha", "selector": "img#captcha", "save_as": "codigo"}]}
    assert "NOT_IN_EXTENSION" in codes(captcha)
    assert "NOT_IN_EXTENSION" not in codes({**captcha, "options": {"run_on": "server"}})


def test_server_refuses_extension_routine_before_opening_the_browser() -> None:
    browser = ScriptedBrowser({"https://web.whatsapp.com": "<p>x</p>"})
    fake = FakeRun({**BASE, "options": {"run_on": "browser_extension"}})
    with pytest.raises(SkillFailure) as exc:
        asyncio.run(execute_routine(fake, lambda kind, options: browser))
    error = exc.value.error
    assert error.code == "RUNS_IN_EXTENSION" and "Navegação Auxiliada" in error.what
    assert "Onde Roda" in error.fix and browser.pages_visited == 0
