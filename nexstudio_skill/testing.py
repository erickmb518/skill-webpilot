# -*- coding: utf-8 -*-
"""
nexstudio_skill/testing.py - Run the nexStudio installer report against the plugin, on this machine.

``validate_locally(skill)`` starts the plugin and an in-memory host API on 127.0.0.1, signs calls with a key made for
the run, and runs the same validation the nexStudio installer runs (``contract.validation.validate_plugin``). A plugin
that passes here passes the installer, except for what depends on the network between nexStudio and the plugin.
"""
import asyncio
import socket
import threading
import time
from typing import Any, Iterator, Optional

import uvicorn
from contextlib import contextmanager
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .app import Skill
from .contract.validation.report import Report
from .contract.validation.runner import validate_plugin
from .local_client import LocalPluginClient
from .local_host import LocalConformanceHost, LocalHost


class LocalServer:
    """An ASGI app served on 127.0.0.1 in a background thread (random free port)."""

    def __init__(self, app: Any) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind(("127.0.0.1", 0))
        self.base_url = f"http://127.0.0.1:{self._socket.getsockname()[1]}"
        config = uvicorn.Config(app, log_level="warning", lifespan="on", timeout_graceful_shutdown=1)
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, kwargs={"sockets": [self._socket]}, daemon=True)

    def __enter__(self) -> "LocalServer":
        self._thread.start()
        deadline = time.monotonic() + 15
        while not self._server.started:
            if time.monotonic() > deadline or not self._thread.is_alive():
                raise RuntimeError("o servidor local não subiu em 15 s")
            time.sleep(0.02)
        return self

    def __exit__(self, *_: Any) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)
        self._socket.close()


@contextmanager
def local_harness(skill: Skill) -> Iterator[tuple]:
    """
    Plugin + host API on 127.0.0.1, with the plugin trusting a key made for this run.

    @pattern Test Harness
    @governedBy docs/skills/VALIDACAO.md
    @preExecution ``skill`` with its executors registered.
    @postExecution Yields ``(client, conformance_host, plugin_url)``; both servers stop on exit.
    """
    key = Ed25519PrivateKey.generate()
    skill.keys.trust(key.public_key(), "local")
    host = LocalHost(Ed25519PrivateKey.generate())
    with LocalServer(host.app) as host_server, LocalServer(skill.asgi_app()) as plugin_server:
        client = LocalPluginClient(plugin_server.base_url, key)
        yield client, LocalConformanceHost(host, host_server.base_url, client, skill.raw_manifest), plugin_server.base_url


async def validate_locally_async(skill: Skill) -> Report:
    """Run the whole installer report against ``skill`` (async version)."""
    with local_harness(skill) as (client, conformance, _):
        return await validate_plugin(client, conformance)


def validate_locally(skill: Skill) -> Report:
    """Run the whole installer report against ``skill``."""
    return asyncio.run(validate_locally_async(skill))


def format_report(report: Report, *, only_problems: bool = False) -> str:
    """Report as text: one line per check, with what to fix and the guide anchor."""
    lines = []
    for check in report.checks:
        if only_problems and check.status == "passed":
            continue
        mark = {"passed": "ok  ", "failed": "FALHA", "skipped": "pulou"}.get(check.status, check.status)
        lines.append(f"[{mark}] {check.id}: {check.detail}")
        if check.status == "failed" and check.fix:
            lines.append(f"        Como corrigir: {check.fix}  ({check.guide})")
    passed = sum(1 for c in report.checks if c.status == "passed")
    lines.append(f"\n{passed}/{len(report.checks)} checagens passaram.")
    return "\n".join(lines)


def all_passed(report: Report, *, allow_skipped: Optional[bool] = False) -> bool:
    """True when every check passed (skipped counts as passed only with ``allow_skipped``)."""
    return all(c.status == "passed" or (allow_skipped and c.status == "skipped") for c in report.checks)
