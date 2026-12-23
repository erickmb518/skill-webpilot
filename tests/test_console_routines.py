# -*- coding: utf-8 -*-
"""
tests/test_console_routines.py - Saved routines of the local console: input parameters, the page never gets the steps,
and the webhook (key, active routine, required parameters, data in the answer).
"""
import asyncio
from pathlib import Path
from typing import Any, Dict, List, Tuple

from starlette.applications import Starlette
from starlette.testclient import TestClient

from dev.routines import Routines, RoutineStore, check_params
from webpilot_core.result import build_result

SEED = [{"artifact": {"name": "Livros", "engine": "http", "start_url": "https://exemplo.com/",
                      "steps": [{"action": "extract_text", "selector": "h1", "save_as": "titulo"}],
                      "params": [{"name": "cpf", "required": True}]},
         "params": [{"name": "cpf", "value": "111"}]}]


def _client(tmp: Path) -> Tuple[TestClient, List[Dict[str, Any]], RoutineStore]:
    launched: List[Dict[str, Any]] = []

    async def launch(artifact: Dict[str, Any], values: List[Dict[str, str]], keys: Dict[str, str], version: str) -> Tuple[bool, str]:
        launched.append({"values": values, "version": version})
        return True, "e1"

    async def wait(eid: str) -> Dict[str, Any]:
        await asyncio.sleep(0)
        return {"execution_id": eid, "status": "succeeded", "data": {"titulo": "Oi"}, "result": {}, "error": None}

    store = RoutineStore(tmp / "r.json", SEED)
    app = Starlette(routes=Routines(store, launch, wait, dict).routes())
    return TestClient(app), launched, store


def test_page_gets_parameters_and_webhook_but_never_the_steps(tmp_path: Path) -> None:
    client, _, store = _client(tmp_path)
    rid = client.get("/api/routines").json()[0]["id"]
    view = client.get(f"/api/routines/{rid}").json()
    assert view["params"] == [{"name": "cpf", "example": "111"}] and view["steps"] == 1 and "artifact" not in view
    assert view["webhook"]["url"].endswith(f"/webhook/{rid}") and len(view["webhook"]["key"]) > 20
    assert RoutineStore(tmp_path / "r.json", []).get(rid)["artifact"]["name"] == "Livros"  # saved to the file


def test_input_parameters_need_valid_unique_names() -> None:
    assert check_params([{"name": "cpf_servidor", "example": "1"}])[0][0]["example"] == "1"
    assert "não vale" in check_params([{"name": "CPF"}])[1]
    assert "duas vezes" in check_params([{"name": "a"}, {"name": "a"}])[1]


def test_webhook_key_active_and_required_parameters(tmp_path: Path) -> None:
    client, launched, store = _client(tmp_path)
    rid = client.get("/api/routines").json()[0]["id"]
    key = store.get(rid)["key"]
    assert client.post(f"/webhook/{rid}", json={"cpf": "1"}, headers={"X-Webhook-Key": "errada"}).status_code == 401
    assert client.post(f"/webhook/{rid}", json={}, headers={"X-Webhook-Key": key}).status_code == 422
    ok = client.post(f"/webhook/{rid}", json={"cpf": "999"}, headers={"X-Webhook-Key": key})
    assert ok.status_code == 200 and ok.json()["data"] == {"titulo": "Oi"}
    assert launched[-1] == {"values": [{"name": "cpf", "value": "999"}], "version": "published"}
    client.post(f"/api/routines/{rid}/active", json={"active": False})
    assert client.post(f"/webhook/{rid}", json={"cpf": "1"}, headers={"X-Webhook-Key": key}).status_code == 409


def test_run_uses_the_examples_and_delete_removes(tmp_path: Path) -> None:
    client, launched, _ = _client(tmp_path)
    rid = client.get("/api/routines").json()[0]["id"]
    assert client.post(f"/api/routines/{rid}/run", json={}).json() == {"execution_id": "e1"}
    assert launched[-1] == {"values": [{"name": "cpf", "value": "111"}], "version": "draft"}
    assert client.delete(f"/api/routines/{rid}").status_code == 200 and client.get("/api/routines").json() == []


def test_result_lists_single_values_for_the_screens() -> None:
    result = build_result(variables={"titulo": "Oi", "tags": ["a", "b"], "itens": [{"x": "1"}]}, order=["titulo", "tags", "itens"],
                          rows_from="itens", pages_visited=1, final_url="https://x/", duration_ms=5, steps=[])
    assert result["values"] == [{"name": "titulo", "value": "Oi"}, {"name": "tags", "value": "a; b"}]
