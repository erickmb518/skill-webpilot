# -*- coding: utf-8 -*-
"""
libs/skill_contract/panel.py - Protocol between nexStudio and a plugin's own panel (``custom_panel``).

nexStudio draws the panel in an isolated frame (``sandbox="allow-scripts allow-forms"``, no same origin, no login of
the user) and talks to it only by ``postMessage``. nexStudio sends ``init`` (panel token, screen and a copy of the
screen data) after the frame loads and ``token`` with a fresh token before the current one expires. The panel may send
``resize``, ``navigate`` (only to nexStudio skill screens) and, on the ``editor`` screen, ``save`` with top-level
fields of the item. Anything else is ignored. The panel token (``purpose=skill_panel``, audience = skill id) lets the
panel call its own plugin; it is never accepted by nexStudio as a login.
"""
from typing import FrozenSet

PANEL_TTL_SECONDS = 300
PANEL_REFRESH_SECONDS = 240

# nexStudio -> panel
MSG_INIT = "nexstudio:init"
MSG_TOKEN = "nexstudio:token"
# panel -> nexStudio
MSG_RESIZE = "nexstudio:resize"
MSG_NAVIGATE = "nexstudio:navigate"
MSG_SAVE = "nexstudio:save"

PANEL_MESSAGES: FrozenSet[str] = frozenset({MSG_RESIZE, MSG_NAVIGATE, MSG_SAVE})
MIN_HEIGHT = 120
MAX_HEIGHT = 2000
NAVIGATE_PREFIX = "/skills/"
