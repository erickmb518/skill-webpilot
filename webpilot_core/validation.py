# -*- coding: utf-8 -*-
"""
webpilot_core/validation.py - Rules of a routine beyond the JSON Schema (``webpilot_validate`` and the runner).

Checked without network: addresses (scheme and internal names), declared parameters, step fields per action, CSS
selectors used for extraction, placeholders (a variable must be saved by an earlier step) and the removed site keys.
"""
from typing import Any, Dict, List, Set

import soupsieve
from nexstudio_skill import ValidationIssue

from webpilot_core.actions import ACTIONS, MAX_PAGES, MAX_WAIT_MS, NAME_RE, STATES, parse_field
from webpilot_core.errors import PilotError
from webpilot_core.safe_http import normalize_url
from webpilot_core.captcha import SERVICES as CAPTCHA_SERVICES
from webpilot_core.routine_settings import EXTENSION_FORBIDDEN_ACTIONS
from webpilot_core.templating import malformed, references

# Text fields of a step that accept placeholders, and the only ones where a secret may appear.
TEMPLATED = ("url", "value", "selector", "contains", "filename")
CSS_ACTIONS = ("extract_text", "extract_attribute", "extract_table", "extract_list", "assert")
LIST_ACTIONS = ("extract_list", "extract_table")


def _issue(path: str, code: str, message: str, fix: str, severity: str = "error") -> ValidationIssue:
    return ValidationIssue(path=path, code=code, message=message[:500], fix=fix[:500], severity=severity)


def _check_css(selector: str, path: str, issues: List[ValidationIssue]) -> None:
    if not selector or "{{" in selector:
        return
    try:
        soupsieve.compile(selector)
    except Exception:  # noqa: BLE001 - any parse error of the selector is the same problem for the person
        issues.append(_issue(path, "INVALID_SELECTOR", f"o seletor '{selector[:120]}' não é um seletor CSS válido",
                             "Use um seletor CSS (ex.: div.produto, #preco, table.lista); Inspecionar sugere os "
                             "seletores da página."))


def _check_url(url: str, path: str, issues: List[ValidationIssue]) -> None:
    text = (url or "").strip()
    if not text or "{{" in text or text.lower().startswith("data:"):
        return
    try:
        normalize_url(text)
    except PilotError as exc:
        issues.append(_issue(path, exc.code, exc.what, exc.fix))


def _check_placeholders(text: str, path: str, field: str, params: Set[str], saved: Set[str],
                        issues: List[ValidationIssue], action: str = "") -> None:
    for bad in malformed(text):
        issues.append(_issue(path, "INVALID_PLACEHOLDER", f"'{bad[:60]}' não é um valor conhecido",
                             "Use {{params.nome}} ou {{vars.nome}}."))
    for root, name in references(text):
        if root == "params" and name not in params:
            issues.append(_issue(path, "UNKNOWN_PARAM", f"o parâmetro '{name}' não está declarado",
                                 "Declare o parâmetro na lista Parâmetros ou corrija o nome."))
        elif root == "vars" and name not in saved:
            issues.append(_issue(path, "UNKNOWN_VARIABLE", f"a variável '{name}' não é guardada antes deste passo",
                                 "Ponha antes um passo de extração com Guardar Como igual a esse nome."))
        elif root == "secrets":
            issues.append(_issue(path, "LOGIN_KEYS_REMOVED", f"{{{{secrets.{name}}}}} não existe mais",
                                 "Crie um parâmetro de entrada (ex.: usuario, senha) e use {{params.nome}} no lugar."))


def _check_step(step: Dict[str, Any], i: int, engine: str, params: Set[str], saved: Set[str],
                issues: List[ValidationIssue]) -> None:
    base = f"steps.{i}"
    action = step.get("action", "")
    spec = ACTIONS.get(action)
    if spec is None:
        issues.append(_issue(f"{base}.action", "UNKNOWN_ACTION", f"ação '{action}' desconhecida",
                             "Escolha uma das ações da lista."))
        return
    for name in spec.required:
        value = step.get(name)
        if value in (None, "", []):
            issues.append(_issue(f"{base}.{name}", "MISSING_FIELD", f"a ação {spec.label} precisa do campo '{name}'",
                                 "Preencha o campo no passo."))
    if spec.browser_only and engine == "http":
        issues.append(_issue(f"{base}.action", "STEP_NEEDS_BROWSER", f"{spec.label} só funciona com o motor Navegador",
                             "Troque o motor da rotina para Navegador ou remova o passo."))
    if action == "assert" and not step.get("selector") and not step.get("contains"):
        issues.append(_issue(base, "MISSING_FIELD", "Conferir Página precisa de um seletor ou de um texto",
                             "Informe o seletor que deve existir ou o texto que deve aparecer."))
    if action == "download" and engine == "http":
        _check_css(str(step.get("selector") or ""), f"{base}.selector", issues)
    if action in CSS_ACTIONS:
        _check_css(str(step.get("selector") or ""), f"{base}.selector", issues)
    if action == "extract_list":
        for j, line in enumerate(step.get("fields") or []):
            parsed = parse_field(str(line))
            if parsed is None:
                issues.append(_issue(f"{base}.fields.{j}", "INVALID_FIELD", f"campo '{str(line)[:80]}' fora do formato",
                                     "Escreva 'nome = seletor' ou 'nome = seletor @atributo' (ex.: link = a @href)."))
            else:
                _check_css(parsed[1], f"{base}.fields.{j}", issues)
        if step.get("next_selector"):
            _check_css(str(step["next_selector"]), f"{base}.next_selector", issues)
        pages = step.get("max_pages", 1)
        if not isinstance(pages, int) or not 1 <= pages <= MAX_PAGES:
            issues.append(_issue(f"{base}.max_pages", "INVALID_FIELD", f"páginas deve ficar entre 1 e {MAX_PAGES}",
                                 "Ajuste o número máximo de páginas."))
    if action == "solve_captcha" and str(step.get("service") or "padrao") not in CAPTCHA_SERVICES:
        issues.append(_issue(f"{base}.service", "INVALID_FIELD", f"serviço de captcha '{step.get('service')}' desconhecido",
                             f"Use um destes: {', '.join(CAPTCHA_SERVICES)}."))
    if action == "wait" and not (isinstance(step.get("ms"), int) and 0 < step["ms"] <= MAX_WAIT_MS):
        issues.append(_issue(f"{base}.ms", "INVALID_FIELD", f"o tempo deve ficar entre 1 e {MAX_WAIT_MS} ms",
                             "Informe o tempo de espera em milissegundos (ex.: 2000)."))
    if action == "wait_for" and step.get("state", "visible") not in STATES:
        issues.append(_issue(f"{base}.state", "INVALID_FIELD", "estado de espera desconhecido",
                             "Use visible, hidden ou attached."))
    if action == "goto":
        _check_url(str(step.get("url") or ""), f"{base}.url", issues)
    for field in TEMPLATED:
        if isinstance(step.get(field), str):
            _check_placeholders(step[field], f"{base}.{field}", field, params, saved, issues, action)
    save_as = step.get("save_as")
    if save_as:
        if not NAME_RE.match(str(save_as)):
            issues.append(_issue(f"{base}.save_as", "INVALID_NAME", f"'{save_as}' não é um nome de variável válido",
                                 "Use letras minúsculas, números e _ (ex.: preco_total)."))
        else:
            saved.add(str(save_as))


def _check_run_on(artifact: Dict[str, Any], engine: str, steps: List[Dict[str, Any]],
                  issues: List[ValidationIssue]) -> None:
    """A routine that runs in the person's browser (extension) uses the browser engine and no captcha service."""
    if (artifact.get("options") or {}).get("run_on") != "browser_extension":
        return
    if engine != "browser":
        issues.append(_issue("engine", "EXTENSION_NEEDS_BROWSER", "a rotina roda no navegador da pessoa, mas o motor "
                             "é http", "Escolha o motor Navegador ou mude Onde Roda para Servidor."))
    for i, step in enumerate(steps):
        if step.get("action") in EXTENSION_FORBIDDEN_ACTIONS:
            issues.append(_issue(f"steps.{i}.action", "NOT_IN_EXTENSION", "Resolver Captcha não roda no navegador da "
                                 "pessoa: a chave do serviço fica em Segredos e nunca chega à extensão",
                                 "Tire o passo e deixe a pessoa digitar o código, ou mude Onde Roda para Servidor."))


def validate_routine(artifact: Dict[str, Any]) -> List[ValidationIssue]:
    """
    Validate a routine artifact beyond its JSON Schema.

    @pattern Specification
    @governedBy docs/skills/MANIFESTO.md
    @preExecution ``artifact`` already passed the JSON Schema of the ``routine`` type.
    @postExecution List of issues pointing at the field (``steps.3.selector``); empty when the routine is runnable.
    """
    issues: List[ValidationIssue] = []
    engine = artifact.get("engine", "http")
    params: Set[str] = set()
    for i, param in enumerate(artifact.get("params") or []):
        name = str(param.get("name") or "")
        if not NAME_RE.match(name):
            issues.append(_issue(f"params.{i}.name", "INVALID_NAME", f"'{name}' não é um nome de parâmetro válido",
                                 "Use letras minúsculas, números e _ (ex.: cpf, data_inicio)."))
        elif name in params:
            issues.append(_issue(f"params.{i}.name", "DUPLICATE_PARAM", f"o parâmetro '{name}' aparece duas vezes",
                                 "Deixe um nome só por parâmetro."))
        params.add(name)
    start = str(artifact.get("start_url") or "")
    _check_url(start, "start_url", issues)
    _check_placeholders(start, "start_url", "url", params, set(), issues)
    saved: Set[str] = set()
    list_vars: Set[str] = set()
    steps = artifact.get("steps") or []
    for i, step in enumerate(steps):
        _check_step(step, i, engine, params, saved, issues)
        if step.get("action") in LIST_ACTIONS and step.get("save_as"):
            list_vars.add(str(step["save_as"]))
    _check_run_on(artifact, engine, steps, issues)
    rows_from = (artifact.get("options") or {}).get("rows_from") or ""
    if rows_from and rows_from not in list_vars:
        issues.append(_issue("options.rows_from", "UNKNOWN_VARIABLE", f"'{rows_from}' não é guardado por uma "
                             "Extrair Lista ou Extrair Tabela", "Use o Guardar Como de um desses passos ou deixe vazio."))
    if not steps:
        issues.append(_issue("steps", "NO_STEPS", "a rotina ainda não tem passos",
                             "Acrescente ao menos um passo (ex.: Extrair Texto).", severity="warning"))
    return issues
