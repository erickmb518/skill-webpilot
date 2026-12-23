# -*- coding: utf-8 -*-
"""
webpilot_core/engines - The two engines of a routine and the factory that picks one.
"""
from typing import Any, Dict

from webpilot_core.engines.base import Engine, FileOut
from webpilot_core.engines.browser_engine import BrowserEngine
from webpilot_core.engines.http_engine import HttpEngine


def make_engine(engine: str, options: Dict[str, Any]) -> Engine:
    """Engine of a routine: ``http`` (default) or ``browser``."""
    if engine == "browser":
        return BrowserEngine(viewport=str(options.get("viewport") or "desktop"))
    return HttpEngine()


__all__ = ["Engine", "FileOut", "HttpEngine", "BrowserEngine", "make_engine"]
