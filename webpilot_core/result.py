# -*- coding: utf-8 -*-
"""
webpilot_core/result.py - Builds the run result (within the 256 KB limit) and the files of the collected data.

The result keeps a preview: up to ``PREVIEW_ROWS`` rows and short values. The full data always goes to files
(``<variable>.csv`` for each list of rows and ``dados.json`` with every variable).
"""
import csv
import io
import json
from typing import Any, Dict, List, Optional, Tuple

from webpilot_core.engines.base import FileOut

PREVIEW_ROWS = 200
PREVIEW_VALUE_CHARS = 300
PREVIEW_LIST_ITEMS = 100
MAX_RESULT_BYTES = 200 * 1024


def pick_rows(variables: Dict[str, Any], rows_from: str, order: List[str]) -> Tuple[str, List[Dict]]:
    """The main rows: ``rows_from`` when set, otherwise the last list of rows saved."""
    if rows_from and isinstance(variables.get(rows_from), list):
        return rows_from, variables[rows_from]
    for name in reversed(order):
        if isinstance(variables.get(name), list) and all(isinstance(v, dict) for v in variables[name]):
            return name, variables[name]
    return "", []


def _cut(value: Any) -> Any:
    if isinstance(value, str):
        return value if len(value) <= PREVIEW_VALUE_CHARS else value[: PREVIEW_VALUE_CHARS - 1] + "…"
    return value


def _row_preview(row: Dict[str, Any]) -> Dict[str, Optional[str]]:
    return {str(k)[:64]: (None if v is None else _cut(str(v))) for k, v in row.items()}


def data_preview(variables: Dict[str, Any], rows_name: str) -> Dict[str, Any]:
    """Every variable except the main rows; lists cut to a preview, other row lists only counted."""
    out: Dict[str, Any] = {}
    for name, value in variables.items():
        if name == rows_name:
            continue
        if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            out[name] = f"{len(value)} linhas (arquivo {name}.csv)"
        elif isinstance(value, list):
            out[name] = [_cut(str(v)) for v in value[:PREVIEW_LIST_ITEMS]]
        else:
            out[name] = _cut(value if isinstance(value, (str, int, float, bool)) or value is None else str(value))
    return out


def rows_csv(rows: List[Dict[str, Any]]) -> bytes:
    """Rows as CSV (UTF-8 with BOM, so spreadsheets open accents right; ``;`` as in pt-BR spreadsheets)."""
    columns: List[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, delimiter=";", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: ("" if v is None else v) for k, v in row.items()})
    return ("﻿" + buffer.getvalue()).encode("utf-8")


def data_files(variables: Dict[str, Any]) -> List[FileOut]:
    """One CSV per list of rows and ``dados.json`` with everything collected."""
    files = [FileOut(f"{name}.csv", rows_csv(value), "text/csv")
             for name, value in variables.items()
             if isinstance(value, list) and value and all(isinstance(v, dict) for v in value)]
    if variables:
        body = json.dumps(variables, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        files.append(FileOut("dados.json", body, "application/json"))
    return files


def _values(variables: Dict[str, Any], rows_name: str, order: List[str]) -> List[Dict[str, str]]:
    """Single values the steps saved, as ``{name, value}`` lines (a list of texts becomes one line); for the screens."""
    out: List[Dict[str, str]] = []
    for name in order:
        value = variables.get(name)
        if name == rows_name or value is None or isinstance(value, dict):
            continue
        if isinstance(value, list):
            if not value or any(isinstance(v, (dict, list)) for v in value):
                continue
            value = "; ".join(str(v) for v in value)
        out.append({"name": name, "value": str(value)[:2000]})
    return out[:100]


def build_result(*, variables: Dict[str, Any], order: List[str], rows_from: str, pages_visited: int,
                 final_url: str, duration_ms: int, steps: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Result of a successful run, trimmed to fit the result limit.

    @pattern Builder
    @governedBy docs/skills/EXECUCAO.md
    @preExecution ``variables`` hold what the steps saved, in ``order``.
    @postExecution Dict that follows the ``result_schema`` of ``routine`` and stays under ``MAX_RESULT_BYTES``.
    """
    rows_name, rows = pick_rows(variables, rows_from, order)
    preview = [_row_preview(r) for r in rows[:PREVIEW_ROWS]]
    result = {
        "rows_name": rows_name,
        "row_count": len(rows),
        "rows": preview,
        "data": data_preview(variables, rows_name),
        "values": _values(variables, rows_name, order),
        "pages_visited": pages_visited,
        "final_url": final_url[:2000],
        "duration_ms": duration_ms,
        "steps": steps[:200],
    }
    while len(json.dumps(result, ensure_ascii=False, default=str).encode("utf-8")) > MAX_RESULT_BYTES and result["rows"]:
        result["rows"] = result["rows"][: len(result["rows"]) // 2]
    return result
