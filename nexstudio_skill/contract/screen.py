# -*- coding: utf-8 -*-
"""
libs/skill_contract/screen.py - Declarative screen contract: a grid of rows and columns, each holding a component.

The plugin decides the layout (how many rows, how many columns per row, which component and what it shows); nexStudio
draws it with its own component library, in its design system. Widths are twelfths of the row. A column holds either
one component or nested rows (one nesting level at most). No expressions: visibility is one comparison of one field
(``equals``, ``in`` or ``not_empty``).

Contract 1.2 adds the ``flow`` diagram (the whole ``editor`` screen; each node type brings its own form, a ``Layout``
over ``node.*``), the ``repeat`` list of objects (an item ``Layout`` over ``item.*``), the ``schema_form`` fields built
from a JSON Schema the plugin returns, and ``options_from`` on ``select`` (options returned by a plugin ``read`` tool).
"""
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Iterator, List, Literal, Optional, Tuple, Union

from pydantic import ConfigDict, Field, model_validator

from .common import ContractModel, LocalizedText

ScreenName = Literal["editor", "test_input", "result"]
# Forms inside a screen: a node of the diagram (``node.*``) and an item of a ``repeat`` (``item.*``).
FormName = Literal["node", "item"]
ComponentKind = Literal["input", "display", "action", "panel"]

GRID_COLUMNS = 12
MAX_NESTING = 1


@dataclass(frozen=True)
class ComponentSpec:
    """What a component accepts: its kind, allowed props and whether it reads/writes a source."""

    kind: str
    props: FrozenSet[str]
    source: Literal["required", "optional", "none"]

    @property
    def writable(self) -> bool:
        return self.kind == "input"


def _spec(kind: str, source: str, *props: str) -> ComponentSpec:
    return ComponentSpec(kind=kind, props=frozenset(props), source=source)  # type: ignore[arg-type]


COMPONENTS: Dict[str, ComponentSpec] = {
    "text": _spec("input", "required", "placeholder", "max_length", "help"),
    "textarea": _spec("input", "required", "placeholder", "rows", "help"),
    "number": _spec("input", "required", "min", "max", "step", "help"),
    "select": _spec("input", "required", "options", "options_from", "placeholder", "help"),
    "toggle": _spec("input", "required", "help"),
    "list": _spec("input", "required", "placeholder", "help"),
    "code": _spec("input", "required", "language", "rows", "help"),
    "file": _spec("input", "required", "accept", "max_size_mb", "help"),
    "table": _spec("display", "required", "columns", "page_size"),
    "metric": _spec("display", "required", "unit", "format"),
    "markdown": _spec("display", "optional", "text"),
    "json": _spec("display", "required"),
    "image": _spec("display", "required", "height"),
    "audio": _spec("display", "required"),
    "video": _spec("display", "required", "height"),
    "pdf": _spec("display", "required", "height"),
    "download": _spec("display", "required"),
    "timeline": _spec("display", "optional"),
    "button": _spec("action", "none", "tool", "confirm"),
    "custom_panel": _spec("panel", "none", "panel_id", "height"),
    # 1.2
    "flow": _spec("input", "required", "edges", "help"),
    "repeat": _spec("input", "required", "item", "add_label", "max_items", "help"),
    "schema_form": _spec("input", "required", "schema_from", "help"),
}

# Components that only make sense on one screen, and the ones a form (node or item) may not use.
ONLY_ON: Dict[str, Tuple[str, ...]] = {"flow": ("editor",)}
NOT_IN_FORMS: FrozenSet[str] = frozenset({"flow", "custom_panel", "button", "file"})
MAX_REPEAT_ITEMS = 200

# Source roots each screen may read. Inputs may only write to the writable root of their screen.
SCREEN_SOURCES: Dict[str, Tuple[str, ...]] = {
    "editor": ("artifact.",),
    "test_input": ("input.",),
    "result": ("execution.result.", "execution.input.", "execution.files.", "execution.events"),
    "node": ("node.",),
    "item": ("item.",),
}
WRITABLE_ROOT: Dict[str, Optional[str]] = {"editor": "artifact.", "test_input": "input.", "result": None,
                                           "node": "node.", "item": "item."}

Scalar = Union[str, int, float, bool, None]


class VisibleIf(ContractModel):
    """
    Show the column only when ``source`` passes one comparison: ``equals`` (the default), ``in`` (one of a list) or
    ``not_empty``.
    """

    model_config = ConfigDict(extra="forbid", validate_by_name=True, validate_by_alias=True)

    source: str = Field(min_length=1, max_length=200)
    equals: Scalar = None
    in_: Optional[List[Scalar]] = Field(default=None, alias="in", min_length=1, max_length=50)
    not_empty: Optional[bool] = None

    @model_validator(mode="after")
    def _one_comparison(self) -> "VisibleIf":
        used = [name for name, value in (("equals", self.equals), ("in", self.in_), ("not_empty", self.not_empty))
                if value is not None]
        if len(used) > 1:
            raise ValueError(f"'visible_if' compara de um jeito só; veio {', '.join(used)}")
        return self


class ToolSource(ContractModel):
    """
    A plugin ``read`` tool that feeds a field (``options_from`` of ``select``, ``schema_from`` of ``schema_form``).
    Each value of ``args`` is the ``source`` of another field of the same screen or form.
    """

    tool: str = Field(min_length=1, max_length=64)
    args: Dict[str, str] = Field(default_factory=dict, max_length=10)


class Column(ContractModel):
    """One cell of a row: a component, or nested rows."""

    width: int = Field(ge=1, le=GRID_COLUMNS, description="Width in twelfths of the row.")
    component: Optional[str] = None
    source: Optional[str] = Field(default=None, max_length=200)
    label: Optional[LocalizedText] = None
    props: Dict[str, Any] = Field(default_factory=dict)
    visible_if: Optional[VisibleIf] = None
    rows: Optional[List["Row"]] = None

    @model_validator(mode="after")
    def _component_or_rows(self) -> "Column":
        if (self.component is None) == (self.rows is None):
            raise ValueError("a coluna leva um 'component' ou 'rows', nunca os dois e nunca nenhum")
        return self


class Row(ContractModel):
    """A horizontal line of the grid."""

    columns: List[Column] = Field(min_length=1, max_length=GRID_COLUMNS)


class Layout(ContractModel):
    """A whole screen."""

    rows: List[Row] = Field(default_factory=list)


Column.model_rebuild()


def iter_columns(layout: Layout) -> Iterator[Tuple[str, Column, int]]:
    """
    Walk every column of a layout.

    @pattern Iterator
    @governedBy docs/skills/PLANO.md#44-tela
    @preExecution Parsed layout.
    @postExecution Yields ``(location, column, depth)``; depth 0 for top-level columns.
    """

    def walk(rows: List[Row], prefix: str, depth: int) -> Iterator[Tuple[str, Column, int]]:
        for r, row in enumerate(rows):
            for c, column in enumerate(row.columns):
                location = f"{prefix}rows[{r}].columns[{c}]"
                yield location, column, depth
                if column.rows:
                    yield from walk(column.rows, f"{location}.", depth + 1)

    yield from walk(layout.rows, "", 0)


def iter_rows(layout: Layout) -> Iterator[Tuple[str, Row]]:
    """Walk every row (top-level and nested) with its location."""

    def walk(rows: List[Row], prefix: str) -> Iterator[Tuple[str, Row]]:
        for r, row in enumerate(rows):
            location = f"{prefix}rows[{r}]"
            yield location, row
            for c, column in enumerate(row.columns):
                if column.rows:
                    yield from walk(column.rows, f"{location}.columns[{c}].")

    yield from walk(layout.rows, "")
