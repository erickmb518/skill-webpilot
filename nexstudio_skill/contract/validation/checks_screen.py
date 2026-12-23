# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/checks_screen.py - Checks of the declarative screens (grid, components, sources, labels).

Besides the three screens of each artifact type, contract 1.2 checks the forms inside them: the form of each node type
of the ``flow`` diagram (sources under ``node.``, against ``{label, config: config_schema}``) and the item layout of
each ``repeat`` (sources under ``item.``, against the items of the list it edits).
"""
from typing import Any, Dict, Iterable, List, Mapping, Optional, Union

from ..manifest import ArtifactType, Manifest, NodeType
from ..schema_paths import path_exists, resolve
from ..screen import (
    COMPONENTS, GRID_COLUMNS, MAX_NESTING, NOT_IN_FORMS, ONLY_ON, SCREEN_SOURCES, WRITABLE_ROOT, Column, Layout,
    ToolSource, iter_columns, iter_rows,
)
from ..ui_rules import forbidden_terms_in, label_problems
from .report import CheckResult, from_problems

_TEXT_PROPS = ("placeholder", "help", "text", "confirm", "add_label")
_SCREENS = ("editor", "test_input", "result")
_TOOL_SOURCE_SCOPES = ("read",)
_NODE_TEST_SCOPES = ("read", "draft")

# Known tools: a set of names (scope unknown) or a map name -> scope.
Tools = Optional[Union[Mapping[str, Optional[str]], Iterable[str]]]

_CHECK_IDS = ("screen.components", "screen.widths", "screen.sources", "screen.labels", "screen.forbidden_terms",
              "screen.panel_justified", "screen.flow")


class _Form:
    """Where a layout lives and what its sources resolve against."""

    def __init__(self, name: str, prefix: str, schema: Dict[str, Any], artifact: ArtifactType) -> None:
        self.name = name  # editor, test_input, result, node or item
        self.prefix = prefix  # location in the report
        self.schema = schema  # schema of the writable root of a form (node or item)
        self.artifact = artifact


def node_schema(node_type: NodeType) -> Dict[str, Any]:
    """Schema a node form resolves its sources against: ``node.label`` and ``node.config.*``."""
    return {"type": "object", "properties": {"id": {"type": "string"}, "type": {"type": "string"},
                                             "label": {"type": "string"}, "config": node_type.config_schema}}


def _source_problem(form: _Form, source: str, component: Optional[str]) -> Optional[str]:
    screen, artifact = form.name, form.artifact
    roots = SCREEN_SOURCES[screen]
    if source == "execution.events":
        return None if (screen == "result" and component in (None, "timeline")) else \
            "'execution.events' só alimenta 'timeline' na tela de resultado"
    if not any(source.startswith(root) for root in roots):
        return f"'{source}' fora do que '{screen}' pode ler ({', '.join(roots)})"
    if screen in ("node", "item"):
        schema, path = form.schema, source[len(f"{screen}."):]
    elif source.startswith("artifact."):
        schema, path = artifact.schema_, source[len("artifact."):]
    elif source.startswith("input."):
        schema, path = artifact.input_schema, source[len("input."):]
    elif source.startswith("execution.input."):
        schema, path = artifact.input_schema, source[len("execution.input."):]
    elif source.startswith("execution.result."):
        schema, path = artifact.result_schema, source[len("execution.result."):]
    else:  # execution.files.<name>
        name = source[len("execution.files."):]
        return None if name and "." not in name else f"'{source}': use 'execution.files.<nome>'"
    return None if path_exists(schema, path) else f"'{source}' não existe no esquema declarado"


def _schema_at(form: _Form, source: str) -> Optional[Dict[str, Any]]:
    if form.name in ("node", "item"):
        return resolve(form.schema, source[len(f"{form.name}."):])
    if source.startswith("artifact."):
        return resolve(form.artifact.schema_, source[len("artifact."):])
    if source.startswith("input."):
        return resolve(form.artifact.input_schema, source[len("input."):])
    return None


def _texts(column: Column) -> Iterable[str]:
    for text in (column.label or {}).values():
        yield text
    for prop in _TEXT_PROPS:
        value = column.props.get(prop)
        if isinstance(value, str):
            yield value
    for key in ("options", "columns"):
        for item in column.props.get(key) or []:
            if isinstance(item, dict) and isinstance(item.get("label"), str):
                yield item["label"]


def _scope_of(tools: Tools, name: str) -> Optional[str]:
    return tools.get(name) if isinstance(tools, Mapping) else None


def _tool_source_problems(form: _Form, where: str, prop: str, raw: Any, tools: Tools) -> List[str]:
    try:
        source = ToolSource.model_validate(raw)
    except Exception:  # noqa: BLE001 - the shape problem is reported, not raised
        return [f"{where}: '{prop}' precisa de {{tool, args}}"]
    problems = []
    if tools is not None:
        if source.tool not in tools:
            problems.append(f"{where}: '{prop}' aponta para ferramenta inexistente {source.tool!r}")
        else:
            scope = _scope_of(tools, source.tool)
            if isinstance(tools, Mapping) and scope not in _TOOL_SOURCE_SCOPES:
                problems.append(f"{where}: '{prop}' só usa ferramenta de leitura; {source.tool!r} é {scope!r}")
    for arg, arg_source in source.args.items():
        problem = _source_problem(form, arg_source, None)
        if problem:
            problems.append(f"{where}: '{prop}.args.{arg}': {problem}")
    return problems


def _layout_checks(form: _Form, layout: Layout, tools: Tools, panels: set, out: Dict[str, List[str]]) -> None:
    for where, row in iter_rows(layout):
        total = sum(c.width for c in row.columns)
        if total > GRID_COLUMNS:
            out["screen.widths"].append(f"{form.prefix}.{where}: larguras somam {total} (máximo {GRID_COLUMNS})")
    for where, column, depth in iter_columns(layout):
        _column_checks(form, f"{form.prefix}.{where}", column, depth, tools, panels, out)


def _column_checks(form: _Form, where: str, column: Column, depth: int, tools: Tools, panels: set,
                   out: Dict[str, List[str]]) -> None:
    screen = form.name
    if depth > MAX_NESTING:
        out["screen.components"].append(f"{where}: aninhamento acima de {MAX_NESTING} nível")
    if column.component is None:
        return
    spec = COMPONENTS.get(column.component)
    if spec is None:
        out["screen.components"].append(f"{where}: componente '{column.component}' não existe na biblioteca")
        return
    extra = sorted(set(column.props) - spec.props)
    if extra:
        out["screen.components"].append(f"{where}: '{column.component}' não aceita {', '.join(extra)}")
    if column.component in ONLY_ON and screen not in ONLY_ON[column.component]:
        out["screen.components"].append(
            f"{where}: '{column.component}' só existe na tela {', '.join(ONLY_ON[column.component])}")
    if screen in ("node", "item") and column.component in NOT_IN_FORMS:
        out["screen.components"].append(f"{where}: '{column.component}' não entra em formulário de nó ou de item")
    if spec.source == "required" and not column.source:
        out["screen.sources"].append(f"{where}: '{column.component}' precisa de 'source'")
    if spec.source == "none" and column.source:
        out["screen.sources"].append(f"{where}: '{column.component}' não usa 'source'")
    if column.source:
        problem = _source_problem(form, column.source, column.component)
        if problem:
            out["screen.sources"].append(f"{where}: {problem}")
        root = WRITABLE_ROOT[screen]
        if spec.writable and (root is None or not column.source.startswith(root)):
            out["screen.sources"].append(f"{where}: campo de entrada só grava em '{root or '(nenhum)'}' nesta tela")
    if column.visible_if:
        problem = _source_problem(form, column.visible_if.source, None)
        if problem:
            out["screen.sources"].append(f"{where}.visible_if: {problem}")
    if spec.kind in ("input", "action") and not column.label and column.component != "flow":
        out["screen.labels"].append(f"{where}: '{column.component}' precisa de 'label'")
    for lang, text in (column.label or {}).items():
        out["screen.labels"] += [f"{where}.label[{lang}]: {p}" for p in label_problems(text) if "tecnologia" not in p]
    for text in _texts(column):
        terms = forbidden_terms_in(text)
        if terms:
            out["screen.forbidden_terms"].append(f"{where}: cita tecnologia interna ({', '.join(terms)})")
    if column.component == "button":
        tool = column.props.get("tool")
        if not isinstance(tool, str) or (tools is not None and tool not in tools):
            out["screen.components"].append(f"{where}: botão aponta para ferramenta inexistente {tool!r}")
    if column.component == "custom_panel" and column.props.get("panel_id") not in panels:
        out["screen.panel_justified"].append(
            f"{where}: painel {column.props.get('panel_id')!r} não declarado em 'custom_panels'"
        )
    if column.component == "select" and "options_from" in column.props:
        if "options" in column.props:
            out["screen.components"].append(f"{where}: 'select' usa 'options' ou 'options_from', nunca os dois")
        out["screen.components"] += _tool_source_problems(form, where, "options_from", column.props["options_from"],
                                                          tools)
    if column.component == "schema_form":
        if "schema_from" not in column.props:
            out["screen.components"].append(f"{where}: 'schema_form' precisa de 'schema_from'")
        else:
            out["screen.components"] += _tool_source_problems(form, where, "schema_from",
                                                              column.props["schema_from"], tools)
    if column.component == "repeat":
        _repeat_checks(form, where, column, tools, panels, out)


def _repeat_checks(form: _Form, where: str, column: Column, tools: Tools, panels: set,
                   out: Dict[str, List[str]]) -> None:
    if form.name == "item":
        out["screen.components"].append(f"{where}: 'repeat' não entra dentro de outro 'repeat'")
        return
    list_schema = _schema_at(form, column.source or "") if column.source else None
    items = list_schema.get("items") if isinstance(list_schema, dict) else None
    if not isinstance(list_schema, dict) or list_schema.get("type") != "array" or not isinstance(items, dict):
        out["screen.sources"].append(f"{where}: 'repeat' precisa de 'source' numa lista de objetos")
        return
    try:
        item_layout = Layout.model_validate(column.props.get("item") or {})
    except Exception:  # noqa: BLE001
        out["screen.components"].append(f"{where}: 'repeat.item' precisa ser um layout (rows e columns)")
        return
    if not item_layout.rows:
        out["screen.components"].append(f"{where}: 'repeat.item' está vazio")
        return
    item_form = _Form("item", f"{where}.item", items, form.artifact)
    _layout_checks(item_form, item_layout, tools, panels, out)


def _flow_checks(artifact: ArtifactType, tools: Tools, panels: set, out: Dict[str, List[str]]) -> None:
    prefix = f"{artifact.type}.editor"
    flows = [(w, c) for w, c, _ in iter_columns(artifact.screens.editor) if c.component == "flow"]
    if not flows:
        if artifact.node_types:
            out["screen.flow"].append(f"{artifact.type}: declara 'node_types' sem um 'flow' na tela de edição")
        return
    where, column = flows[0]
    own_row = next((r for w, r in iter_rows(artifact.screens.editor) if where.startswith(f"{w}.columns[")), None)
    if len(flows) > 1 or "." in where.split(".columns[", 1)[1] or own_row is None or len(own_row.columns) != 1 \
            or column.width != GRID_COLUMNS:
        out["screen.flow"].append(f"{prefix}: o 'flow' é um só e ocupa sozinho uma linha de primeiro nível (largura 12)")
    for label, source in (("source", column.source), ("props.edges", column.props.get("edges"))):
        schema = resolve(artifact.schema_, source[len("artifact."):]) if isinstance(source, str) and \
            source.startswith("artifact.") else None
        if not isinstance(schema, dict) or schema.get("type") != "array":
            out["screen.flow"].append(f"{prefix}.{where}: '{label}' precisa apontar para uma lista do item")
    if not artifact.node_types:
        out["screen.flow"].append(f"{artifact.type}: o 'flow' precisa de 'node_types' no tipo de artefato")
    for node_type in artifact.node_types:
        node_prefix = f"{artifact.type}.node_types[{node_type.type}]"
        for lang, text in node_type.label.items():
            out["screen.labels"] += [f"{node_prefix}.label[{lang}]: {p}" for p in label_problems(text)]
        for port in [*node_type.inputs, *node_type.outputs]:
            for lang, text in (port.label or {}).items():
                out["screen.labels"] += [f"{node_prefix}.ports[{port.name}][{lang}]: {p}" for p in label_problems(text)]
        if node_type.config_schema.get("type") != "object":
            out["screen.flow"].append(f"{node_prefix}.config_schema: a raiz precisa ser 'type: object'")
        form = _Form("node", f"{node_prefix}.form", node_schema(node_type), artifact)
        for extra in (node_type.outputs_when, node_type.dynamic_outputs):
            if extra is not None and _source_problem(form, extra.source, None):
                out["screen.flow"].append(f"{node_prefix}: '{extra.source}' não existe em 'config_schema'")
        _layout_checks(form, node_type.form, tools, panels, out)
    if artifact.node_test_tool and tools is not None:
        if artifact.node_test_tool not in tools:
            out["screen.flow"].append(f"{artifact.type}: 'node_test_tool' {artifact.node_test_tool!r} não existe")
        elif isinstance(tools, Mapping) and _scope_of(tools, artifact.node_test_tool) not in _NODE_TEST_SCOPES:
            out["screen.flow"].append(f"{artifact.type}: 'node_test_tool' precisa ser de leitura ou rascunho")


def check_screens(manifest: Manifest, tool_names: Tools = None) -> List[CheckResult]:
    """
    Check every declarative screen of every artifact type, and the forms inside them.

    @pattern Specification
    @governedBy docs/skills/PLANO.md#44-tela
    @preExecution Valid manifest; ``tool_names`` when the tools are known (a set of names, or a map name -> scope
                  so the tools that feed fields are also checked to be ``read``).
    @postExecution One result per fixed ``screen.*`` check.
    """
    out: Dict[str, List[str]] = {k: [] for k in _CHECK_IDS}
    panels = {p.id for p in manifest.custom_panels}
    for artifact in manifest.artifact_types:
        for screen in _SCREENS:
            layout: Layout = getattr(artifact.screens, screen)
            _layout_checks(_Form(screen, f"{artifact.type}.{screen}", {}, artifact), layout, tool_names, panels, out)
        if not artifact.screens.editor.rows:
            out["screen.components"].append(f"{artifact.type}.editor: a tela de edição está vazia")
        _flow_checks(artifact, tool_names, panels, out)
    return [
        from_problems("screen.components", out["screen.components"],
                      "Use só componentes e propriedades da biblioteca (docs/skills/TELAS.md)."),
        from_problems("screen.widths", out["screen.widths"], "Faça as larguras de cada linha somarem até 12."),
        from_problems("screen.sources", out["screen.sources"],
                      "Aponte 'source' para um campo declarado no esquema da tela."),
        from_problems("screen.labels", out["screen.labels"], "Dê rótulo de até 2 palavras a entradas e botões."),
        from_problems("screen.forbidden_terms", out["screen.forbidden_terms"],
                      "Troque o nome técnico pela função de negócio (ex.: 'Transcrição')."),
        from_problems("screen.panel_justified", out["screen.panel_justified"],
                      "Declare o painel em 'custom_panels' com justificativa, ou use componentes da biblioteca."),
        from_problems("screen.flow", out["screen.flow"],
                      "Ponha o 'flow' sozinho na tela de edição e declare 'node_types' (docs/skills/TELAS.md)."),
    ]
