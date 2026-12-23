# -*- coding: utf-8 -*-
"""
libs/skill_contract/validation/checks_manifest.py - Checks of the manifest itself.
"""
from typing import Any, Dict, List, Optional, Tuple

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import ValidationError

from ..manifest import Manifest
from ..ui_rules import forbidden_terms_in, label_problems
from .report import CheckResult, failed, from_problems, passed, skipped
from ..version import CONTRACT_VERSION, is_compatible


def _pydantic_problems(err: ValidationError) -> List[str]:
    problems = []
    for item in err.errors():
        location = ".".join(str(part) for part in item.get("loc", ())) or "(raiz)"
        problems.append(f"{location}: {item.get('msg', '')}")
    return problems


def _schema_problems(manifest: Manifest) -> List[str]:
    problems = []
    for artifact in manifest.artifact_types:
        for field, schema in (("schema", artifact.schema_), ("input_schema", artifact.input_schema),
                              ("result_schema", artifact.result_schema)):
            where = f"artifact_types[{artifact.type}].{field}"
            try:
                Draft202012Validator.check_schema(schema)
            except SchemaError as exc:
                problems.append(f"{where}: JSON Schema inválido ({exc.message})")
                continue
            if schema.get("type") != "object":
                problems.append(f"{where}: a raiz precisa ser 'type: object'")
            if field != "result_schema" and schema.get("additionalProperties") is not False:
                problems.append(f"{where}: precisa de 'additionalProperties: false' (esquema fechado)")
    return problems


def check_manifest(raw: Any) -> Tuple[Optional[Manifest], List[CheckResult]]:
    """
    Parse and check the manifest.

    @pattern Specification
    @governedBy docs/skills/PLANO.md#41-manifesto
    @preExecution Raw JSON fetched from ``/.well-known/nexstudio-skill.json``.
    @postExecution ``(manifest, checks)``; ``manifest`` is None when the shape is invalid (the other checks are skipped).
    """
    if not isinstance(raw, dict):
        return None, [
            failed("manifest.schema", "o manifesto não é um objeto JSON",
                   "Sirva em /.well-known/nexstudio-skill.json um objeto JSON no formato do contrato."),
            *[skipped(i, "manifesto inválido") for i in
              ("manifest.contract_version", "manifest.labels", "manifest.acceptance_coverage")],
        ]
    try:
        manifest = Manifest.model_validate(raw)
    except ValidationError as err:
        return None, [
            from_problems("manifest.schema", _pydantic_problems(err),
                          "Ajuste o manifesto ao formato do contrato (docs/skills/MANIFESTO.md)."),
            *[skipped(i, "manifesto inválido") for i in
              ("manifest.contract_version", "manifest.labels", "manifest.acceptance_coverage")],
        ]

    checks = [from_problems("manifest.schema", _schema_problems(manifest),
                            "Declare esquemas JSON válidos, com raiz 'object' e fechados.")]
    if is_compatible(manifest.contract_version):
        checks.append(passed("manifest.contract_version", f"contrato {manifest.contract_version}"))
    else:
        checks.append(failed(
            "manifest.contract_version",
            f"o plugin segue o contrato {manifest.contract_version!r}; este nexStudio fala {CONTRACT_VERSION}",
            f"Atualize o plugin para o contrato {CONTRACT_VERSION} com o Kit Dev desta instalação.",
        ))
    checks.append(from_problems("manifest.labels", _label_problems(manifest),
                                "Use rótulos de até 2 palavras, sem nomes de tecnologia interna."))
    checks.append(from_problems("manifest.acceptance_coverage", _coverage_problems(manifest),
                                "Declare, por tipo de artefato, um cenário de sucesso, um de falha e, se cancelável, "
                                "um de cancelamento."))
    return manifest, checks


def _label_problems(manifest: Manifest) -> List[str]:
    problems: List[str] = []
    labels: List[Tuple[str, Dict[str, str]]] = [("name", manifest.name)]
    labels += [(f"artifact_types[{a.type}].label", a.label) for a in manifest.artifact_types]
    for where, texts in labels:
        for lang, text in texts.items():
            problems += [f"{where}[{lang}]: {p}" for p in label_problems(text)]
    for lang, text in manifest.description.items():
        terms = forbidden_terms_in(text)
        if terms:
            problems.append(f"description[{lang}]: cita tecnologia interna ({', '.join(terms)})")
    return problems


def _coverage_problems(manifest: Manifest) -> List[str]:
    problems = []
    for artifact in manifest.artifact_types:
        statuses = {s.expect.status for s in manifest.acceptance if s.artifact_type == artifact.type}
        needed = {"succeeded", "failed"} | ({"cancelled"} if artifact.execution.cancellable else set())
        missing = sorted(needed - statuses)
        if missing:
            problems.append(f"'{artifact.type}' sem cenário de aceite: {', '.join(missing)}")
    return problems
