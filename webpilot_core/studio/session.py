# -*- coding: utf-8 -*-
"""
webpilot_core/studio/session.py - Live studio sessions: one open browser page per person, shared by panel and Coach.

The studio panel (what the person sees and clicks) and the Coach tools (what the AI does) drive the same page, so a
session is keyed by company and person (``tenant_id``, token ``sub``). Sessions live in the plugin process, close
after ``IDLE_SECONDS`` without use or ``MAX_LIFETIME_SECONDS`` in all, and the process holds at most ``MAX_SESSIONS``.
Every request of the page goes through the same address guard as a run (``BrowserEngine``).
"""
import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from webpilot_core.engines.browser_engine import BrowserEngine
from webpilot_core.errors import PilotError
from webpilot_core.studio.screencast import Screencast

MAX_SESSIONS = 6
IDLE_SECONDS = 600
MAX_LIFETIME_SECONDS = 1800
MAX_STEPS = 100
Key = Tuple[str, str]


@dataclass
class StudioSession:
    """One person's open page and the steps recorded so far."""

    key: Key
    engine: BrowserEngine
    start_url: str = ""
    steps: List[Dict[str, Any]] = field(default_factory=list)
    params: Set[str] = field(default_factory=set)
    examples: Dict[str, str] = field(default_factory=dict)
    secret: Callable[[str], str] = field(default=lambda _n: "", repr=False)
    model: Any = field(default=None, repr=False)  # nexStudio's AI of the last panel request (``model_url``/``token``)
    ai_model: str = ""  # the routine's model (``options.ai_model``), sent when the Studio opens
    elements: List[Dict[str, Any]] = field(default_factory=list)
    version: int = 0
    notice: str = ""
    created: float = field(default_factory=time.monotonic)
    touched: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_frame: bytes = b""
    cast: Optional[Screencast] = None

    @property
    def page(self) -> Any:
        return self.engine._page

    def touch(self) -> None:
        self.touched = time.monotonic()

    def expired(self, now: float) -> bool:
        return now - self.touched > IDLE_SECONDS or now - self.created > MAX_LIFETIME_SECONDS

    def changed(self, notice: str = "") -> None:
        """Steps or page changed: the panel and the Coach see a new ``version`` (and the notice, if any)."""
        self.version += 1
        if notice:
            self.notice = notice

    def add_step(self, step: Dict[str, Any], index: Optional[int] = None) -> int:
        if len(self.steps) >= MAX_STEPS:
            raise PilotError("TOO_MANY_STEPS", "A rotina do estúdio chegou ao limite de passos.",
                             f"O estúdio grava até {MAX_STEPS} passos.",
                             "Envie os passos ao editor e divida a tarefa em rotinas menores.")
        last = self.steps[-1] if self.steps else None
        if index is None and step.get("action") == "scroll" and last and last.get("action") == "scroll":
            last["amount"] = max(-20000, min(20000, int(last.get("amount") or 0) + int(step.get("amount") or 0)))
            self.changed()
            return len(self.steps) - 1  # scrolling in a row is one step
        position = len(self.steps) if index is None else max(0, min(index, len(self.steps)))
        self.steps.insert(position, step)
        self.changed()
        return position

    def routine(self) -> Dict[str, Any]:
        """The recorded work as a routine draft (browser engine)."""
        return {"name": "Estúdio", "engine": "browser", "start_url": self.start_url,
                "params": [{"name": p, "label": p.replace("_", " ").capitalize()} for p in sorted(self.params)],
                "steps": [dict(s) for s in self.steps]}


def not_open() -> PilotError:
    return PilotError("STUDIO_NOT_OPEN", "Nenhum estúdio está aberto para você.",
                      "O estúdio fecha sozinho depois de 10 minutos sem uso, ou ainda não foi aberto.",
                      "Abra o estúdio de novo com o endereço inicial da rotina.")


class StudioStore:
    """Open sessions of this process."""

    def __init__(self) -> None:
        self._sessions: Dict[Key, StudioSession] = {}

    def __len__(self) -> int:
        return len(self._sessions)

    @staticmethod
    def key(tenant_id: str, user: str) -> Key:
        if not tenant_id or not user:
            raise PilotError("STUDIO_NO_PERSON", "O estúdio precisa saber quem está usando.",
                             "O token da chamada não traz empresa e pessoa.",
                             "Abra o estúdio pela tela do nexStudio, com login.")
        return (tenant_id, user)

    async def sweep(self) -> None:
        now = time.monotonic()
        for key in [k for k, s in self._sessions.items() if s.expired(now)]:
            await self.close(key)

    async def open(self, key: Key, engine: BrowserEngine) -> StudioSession:
        """Open (or reopen) the session of ``key``; the previous page of the same person is closed first."""
        await self.sweep()
        await self.close(key)
        if len(self._sessions) >= MAX_SESSIONS:
            await engine.close()
            raise PilotError("STUDIO_BUSY", "O estúdio está cheio agora.",
                             f"Esta instalação mantém até {MAX_SESSIONS} estúdios abertos ao mesmo tempo.",
                             "Tente de novo em alguns minutos; estúdios parados fecham sozinhos em 10 minutos.")
        session = StudioSession(key=key, engine=engine)
        self._sessions[key] = session
        return session

    async def get(self, key: Key) -> StudioSession:
        await self.sweep()
        session = self._sessions.get(key)
        if session is None:
            raise not_open()
        session.touch()
        return session

    def peek(self, key: Key) -> Optional[StudioSession]:
        return self._sessions.get(key)

    async def close(self, key: Key) -> bool:
        session = self._sessions.pop(key, None)
        if session is None:
            return False
        if session.cast is not None:
            await session.cast.stop()
        await session.engine.close()
        return True


store = StudioStore()


def model_of(session: StudioSession) -> Any:
    """
    nexStudio's AI for a studio action: the current tool call's (Coach), else the last panel request's, with the routine's model.

    @pattern Resolver
    @governedBy AGENTS.md#segurança
    @preExecution ``session`` open; panel requests refresh ``session.model`` (each brings a 5-minute token).
    @postExecution Something with ``model_url`` and ``model_token`` (empty ones give ``AI_NOT_AVAILABLE``).
    """
    from webpilot_core.ai import CurrentCall, choose

    current = CurrentCall()
    return choose(current if current.model_token else session.model, session.ai_model)
