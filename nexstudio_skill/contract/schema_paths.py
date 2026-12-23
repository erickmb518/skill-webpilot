# -*- coding: utf-8 -*-
"""
libs/skill_contract/schema_paths.py - Resolve a dotted path inside a JSON Schema.

Used to check that a screen ``source`` (``artifact.customer.name``) points at a field the plugin declared. Supports
``properties``, array ``items`` (segment ``*`` or a number) and local references (``#/$defs/...``).
"""
from typing import Any, Dict, Optional

_MAX_DEPTH = 32


def _deref(root: Dict[str, Any], node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    seen = 0
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/") or seen > _MAX_DEPTH:
            return None
        target: Any = root
        for part in ref[2:].split("/"):
            if not isinstance(target, dict) or part not in target:
                return None
            target = target[part]
        node = target
        seen += 1
    return node if isinstance(node, dict) else None


def resolve(schema: Dict[str, Any], path: str) -> Optional[Dict[str, Any]]:
    """
    Sub-schema at ``path`` (dotted), or ``None`` when the path does not exist.

    @pattern Interpreter
    @governedBy docs/skills/PLANO.md#44-tela
    @preExecution ``schema`` is a JSON Schema object; ``path`` like ``a.b.*.c`` (``''`` is the root).
    @postExecution The resolved sub-schema with local references followed.
    """
    node = _deref(schema, schema)
    if node is None:
        return None
    if not path:
        return node
    for segment in path.split("."):
        if not segment:
            return None
        if segment == "*" or segment.isdigit():
            items = node.get("items")
            if not isinstance(items, dict):
                return None
            node = _deref(schema, items)
        else:
            props = node.get("properties")
            if not isinstance(props, dict) or segment not in props:
                return None
            node = _deref(schema, props[segment])
        if node is None:
            return None
    return node


def path_exists(schema: Dict[str, Any], path: str) -> bool:
    """True when ``path`` resolves inside ``schema``."""
    return resolve(schema, path) is not None
