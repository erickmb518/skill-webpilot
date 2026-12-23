# -*- coding: utf-8 -*-
"""
dev/routines.py - Saved routines of the local console, standing in for what nexStudio keeps (items, publish state)
and for the webhook proposed to it (docs/proposta-webhook.md).

The page never receives the steps of a routine: only name, state, input parameters (name and example), how many
steps there are and the webhook. The steps go to the studio panel only, to replay them while editing.

Webhook: ``POST /webhook/{id}`` with the header ``X-Webhook-Key`` and a JSON object ``{parameter: value}``. Only an
active routine runs; the answer waits up to ``WEBHOOK_WAIT_S`` and brings the extracted data, or ``202`` with the
address to follow the execution. It runs with the keys typed on the console page (in nexStudio: the keys of the
person who owns the webhook).
"""
import asyncio
import json
import re
import secrets
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

WEBHOOK_WAIT_S = 120
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MAX_PARAMS = 20
Launch = Callable[[Dict[str, Any], List[Dict[str, str]], Dict[str, str], str], Awaitable[Tuple[bool, str]]]


def _problem(status: int, what: str, why: str, fix: str) -> JSONResponse:
    return JSONResponse({"ok": False, "what": what, "why": why, "fix": fix}, status_code=status)


class RoutineStore:
    """Routines in one JSON file (local tests only; ``dev/.rotinas.json`` is not versioned)."""

    def __init__(self, path: Path, seeds: Optional[List[Dict[str, Any]]] = None) -> None:
        self.path = path
        self.items: Dict[str, Dict[str, Any]] = {}
        if path.exists():
            self.items = json.loads(path.read_text(encoding="utf-8"))
        else:  # the console starts empty; tests may pass routines to start with
            for seed in seeds or []:
                self.create(seed.get("artifact") or {}, seed.get("params") or [])

    def save(self) -> None:
        self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")

    def create(self, artifact: Dict[str, Any], values: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        examples = {str(v.get("name")): str(v.get("value") or "") for v in values or [] if isinstance(v, dict)}
        artifact = {"engine": "browser", "steps": [], "params": [], **artifact}
        for param in artifact.get("params") or []:
            param.setdefault("example", examples.get(param.get("name"), ""))
        rid = uuid.uuid4().hex[:12]
        self.items[rid] = {"id": rid, "active": True, "key": secrets.token_urlsafe(24), "artifact": artifact,
                           "updated_at": time.time()}
        self.save()
        return self.items[rid]

    def get(self, rid: str) -> Optional[Dict[str, Any]]:
        return self.items.get(rid)

    def touch(self, item: Dict[str, Any]) -> None:
        item["updated_at"] = time.time()
        self.save()


def check_params(params: Any) -> Tuple[List[Dict[str, Any]], str]:
    """Clean input parameters ``[{name, example}]``; second value is the problem, empty when fine."""
    if not isinstance(params, list) or len(params) > MAX_PARAMS:
        return [], f"Envie uma lista com até {MAX_PARAMS} parâmetros."
    out: List[Dict[str, Any]] = []
    for item in params:
        name = str((item or {}).get("name") or "").strip()
        if not PARAM_NAME.match(name):
            return [], (f"O nome '{name[:40]}' não vale: use letras minúsculas, números e _, começando por letra "
                        "(ex.: cpf_servidor).")
        if any(p["name"] == name for p in out):
            return [], f"O parâmetro '{name}' aparece duas vezes."
        out.append({"name": name, "label": name.replace("_", " ").capitalize(), "required": True,
                    "example": str((item or {}).get("example") or "")[:200]})
    return out, ""


class Routines:
    """Routes of the saved routines and of the webhook."""

    def __init__(self, store: RoutineStore, launch: Launch, wait: Callable[[str], Awaitable[Dict[str, Any]]],
                 keys: Callable[[], Dict[str, str]]) -> None:
        self.store, self.launch, self.wait, self.keys = store, launch, wait, keys

    def _view(self, item: Dict[str, Any], request: Request) -> Dict[str, Any]:
        art = item["artifact"]
        base = str(request.base_url).rstrip("/")
        return {"id": item["id"], "name": art.get("name", ""), "active": item["active"],
                "start_url": art.get("start_url", ""), "steps": len(art.get("steps") or []),
                "params": [{"name": p.get("name", ""), "example": p.get("example", "")} for p in art.get("params") or []],
                "webhook": {"url": f"{base}/webhook/{item['id']}", "key": item["key"]}}

    def _item(self, request: Request) -> Optional[Dict[str, Any]]:
        return self.store.get(request.path_params["rid"])

    async def list(self, request: Request) -> Response:
        items = sorted(self.store.items.values(), key=lambda i: i["artifact"].get("name", "").lower())
        return JSONResponse([{"id": i["id"], "name": i["artifact"].get("name", ""), "active": i["active"]} for i in items])

    async def create(self, request: Request) -> Response:
        name = str((await request.json()).get("name") or "").strip()
        if not name:
            return _problem(422, "A rotina precisa de um nome.", "O nome identifica a rotina na lista.", "Escreva um nome.")
        return JSONResponse(self._view(self.store.create({"name": name[:120]}), request), status_code=201)

    async def read(self, request: Request) -> Response:
        item = self._item(request)
        return JSONResponse(self._view(item, request)) if item else self._missing()

    async def update(self, request: Request) -> Response:
        item = self._item(request)
        if item is None:
            return self._missing()
        body = await request.json()
        name = str(body.get("name") or "").strip()
        params, problem = check_params(body.get("params", []))
        if problem or not name:
            return _problem(422, "Os dados da rotina não foram salvos.", problem or "Falta o nome da rotina.",
                            "Corrija o campo indicado e salve de novo.")
        item["artifact"].update(name=name[:120], params=params)
        self.store.touch(item)
        return JSONResponse(self._view(item, request))

    async def steps(self, request: Request) -> Response:
        """What the studio panel sends with Enviar ao Editor: steps, engine, start address and new parameters."""
        item = self._item(request)
        if item is None:
            return self._missing()
        changes = (await request.json()).get("changes") or {}
        art = item["artifact"]
        for key in ("steps", "engine", "start_url"):
            if key in changes:
                art[key] = changes[key]
        known = {p["name"] for p in art.get("params") or []}
        extra = [p for p in changes.get("params") or [] if isinstance(p, dict) and p.get("name") not in known]
        art["params"] = (art.get("params") or []) + [{**p, "example": p.get("example", "")} for p in extra]
        self.store.touch(item)
        return JSONResponse(self._view(item, request))

    async def panel_data(self, request: Request) -> Response:
        """The routine for the studio panel only (it replays the steps while editing)."""
        item = self._item(request)
        return JSONResponse(item["artifact"]) if item else self._missing()

    async def active(self, request: Request) -> Response:
        item = self._item(request)
        if item is None:
            return self._missing()
        item["active"] = bool((await request.json()).get("active"))
        self.store.touch(item)
        return JSONResponse(self._view(item, request))

    async def new_key(self, request: Request) -> Response:
        item = self._item(request)
        if item is None:
            return self._missing()
        item["key"] = secrets.token_urlsafe(24)
        self.store.touch(item)
        return JSONResponse(self._view(item, request))

    async def delete(self, request: Request) -> Response:
        if self.store.items.pop(request.path_params["rid"], None) is None:
            return self._missing()
        self.store.save()
        return JSONResponse({"ok": True})

    async def run(self, request: Request) -> Response:
        """Executar on the page: the examples of the input parameters are the values."""
        item = self._item(request)
        if item is None:
            return self._missing()
        art = item["artifact"]
        if not art.get("steps"):
            return _problem(422, "A rotina ainda não tem passos.", "Nada foi gravado para ela.",
                            "Clique em Editar, grave os passos no Estúdio e use Enviar ao Editor.")
        values = [{"name": p["name"], "value": str(p.get("example") or "")} for p in art.get("params") or []]
        ok, answer = await self.launch(art, values, (await request.json()).get("secrets") or {}, "draft")
        if not ok:
            return _problem(422, "A execução não começou.", answer, "Edite a rotina e confira os passos.")
        return JSONResponse({"execution_id": answer})

    async def webhook(self, request: Request) -> Response:
        item = self._item(request)
        given = request.headers.get("x-webhook-key", "")
        if item is None or not secrets.compare_digest(given, item["key"]):
            return _problem(401, "Webhook recusado.", "Rotina inexistente ou chave errada.",
                            "Copie de novo o endereço e a chave na tela da rotina (cabeçalho X-Webhook-Key).")
        if not item["active"]:
            return _problem(409, "A rotina está desativada.", "Só rotinas ativas rodam pelo webhook.",
                            "Clique em Ativar na tela da rotina.")
        try:
            body = await request.json() if await request.body() else {}
        except json.JSONDecodeError:
            body = None
        if not isinstance(body, dict):
            return _problem(400, "O corpo não é um objeto JSON.", "O webhook recebe {\"parametro\": \"valor\"}.",
                            "Envie Content-Type: application/json com um objeto.")
        art = item["artifact"]
        missing = [p["name"] for p in art.get("params") or [] if p.get("required", True) and not str(body.get(p["name"], "")).strip()]
        if missing:
            return _problem(422, "Faltam parâmetros de entrada.", "Não vieram: " + ", ".join(missing) + ".",
                            "Envie cada parâmetro no corpo, como no exemplo da tela da rotina.")
        values = [{"name": p["name"], "value": str(body.get(p["name"], ""))} for p in art.get("params") or []]
        ok, answer = await self.launch(art, values, self.keys(), "published")
        if not ok:
            return _problem(422, "A execução não começou.", answer, "Edite a rotina e confira os passos.")
        try:
            done = await asyncio.wait_for(self.wait(answer), WEBHOOK_WAIT_S)
        except asyncio.TimeoutError:
            return JSONResponse({"execution_id": answer, "status": "running",
                                 "follow": f"{str(request.base_url).rstrip('/')}/api/run/{answer}"}, status_code=202)
        return JSONResponse(done, status_code=200 if done.get("status") == "succeeded" else 500)

    @staticmethod
    def _missing() -> JSONResponse:
        return _problem(404, "Rotina não encontrada.", "Ela foi excluída ou o endereço está errado.",
                        "Escolha outra rotina na lista.")

    def routes(self) -> List[Route]:
        return [
            Route("/api/routines", self.list), Route("/api/routines", self.create, methods=["POST"]),
            Route("/api/routines/{rid}", self.read), Route("/api/routines/{rid}", self.update, methods=["PUT"]),
            Route("/api/routines/{rid}", self.delete, methods=["DELETE"]),
            Route("/api/routines/{rid}/steps", self.steps, methods=["POST"]),
            Route("/api/routines/{rid}/panel", self.panel_data),
            Route("/api/routines/{rid}/active", self.active, methods=["POST"]),
            Route("/api/routines/{rid}/key", self.new_key, methods=["POST"]),
            Route("/api/routines/{rid}/run", self.run, methods=["POST"]),
            Route("/webhook/{rid}", self.webhook, methods=["POST"]),
        ]
