# -*- coding: utf-8 -*-
"""
webpilot_core/engines - The two engines of a routine and the factory that picks one.
"""
from typing import Any, Dict, List, Optional

from webpilot_core.engines.base import Engine, FileOut
from webpilot_core.engines.browser_engine import BrowserEngine
from webpilot_core.engines.http_engine import HttpEngine
from webpilot_core.proxy import Proxy


def make_engine(engine: str, options: Dict[str, Any], steps: Optional[List[Dict[str, Any]]] = None,
                proxy: Optional[Proxy] = None) -> Engine:
    """
    Engine of a routine: ``http`` (default) or ``browser``. The browser loads images, media and fonts only when
    the routine asks (``load_images``) or takes screenshots. ``proxy`` (the person's ``WEB_PROXY``) goes to both.
    """
    if engine == "browser":
        shots = any(step.get("action") == "screenshot" for step in steps or [])
        return BrowserEngine(viewport=str(options.get("viewport") or "desktop"),
                             load_media=bool(options.get("load_images")) or shots, proxy=proxy)
    return HttpEngine(proxy=proxy)


__all__ = ["Engine", "FileOut", "HttpEngine", "BrowserEngine", "make_engine"]
