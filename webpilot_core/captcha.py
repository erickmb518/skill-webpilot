# -*- coding: utf-8 -*-
"""
webpilot_core/captcha.py - Reads the text of an image captcha through the service the routine chose.

Services (each one exists only when the plugin host configured it, by environment variables; credentials are never
logged nor returned):

- ``webhook``: the company's own service, n8n style: ``POST {"imagem_base64": ...}`` with ``Authorization: Bearer``,
  answer ``{"texto": ...}`` (``CAPTCHA_WEBHOOK_URL``, ``CAPTCHA_WEBHOOK_TOKEN``);
- ``2captcha`` and ``anticaptcha``: ``ImageToTextTask`` (``TWOCAPTCHA_KEY``, ``ANTICAPTCHA_KEY``);
- ``deathbycaptcha``: image API (``DBC_USERNAME``, ``DBC_PASSWORD``);
- ``ia``: the AI the person chose (their own ``AI_*`` keys), reading the image.

``padrao`` is ``CAPTCHA_SERVICE`` or, without it, the first configured of webhook, 2captcha, anticaptcha,
deathbycaptcha. A service that is missing or fails is an error: no other service is tried behind the person's back.
Only text-in-image captchas: challenges like reCAPTCHA or hCaptcha are not solved.
"""
import asyncio
import base64
import os
import re
from typing import Any, Callable, Dict, List, Optional

import httpx

from webpilot_core.errors import PilotError

SERVICES = ("padrao", "webhook", "2captcha", "anticaptcha", "deathbycaptcha", "ia")
NAMES = {"webhook": "serviço da empresa", "2captcha": "2Captcha", "anticaptcha": "Anti-Captcha",
         "deathbycaptcha": "DeathByCaptcha", "ia": "IA escolhida"}
ENV = {"webhook": ("CAPTCHA_WEBHOOK_URL",), "2captcha": ("TWOCAPTCHA_KEY",), "anticaptcha": ("ANTICAPTCHA_KEY",),
       "deathbycaptcha": ("DBC_USERNAME", "DBC_PASSWORD")}
TASK_API = {"2captcha": "https://api.2captcha.com", "anticaptcha": "https://api.anti-captcha.com"}
DBC_API = "https://api.dbcapi.me/api/captcha"
POLL_SECONDS = 3.0
MAX_WAIT_SECONDS = 90.0
MAX_IMAGE_BYTES = 1_000_000
TEXT_RE = re.compile(r"\s+")


def configured() -> List[str]:
    """Services the plugin host configured (``ia`` is always offered: it uses the person's AI keys)."""
    return [name for name, keys in ENV.items() if all(os.environ.get(k, "").strip() for k in keys)] + ["ia"]


def resolve_service(service: str) -> str:
    """The concrete service of a step (``padrao`` becomes the host's choice)."""
    name = (service or "padrao").strip().lower()
    if name not in SERVICES:
        raise PilotError("CAPTCHA_SERVICE_UNKNOWN", f"O serviço de captcha '{name[:40]}' não existe.",
                         "O passo Resolver Captcha aponta um serviço fora da lista.",
                         f"Use um destes: {', '.join(SERVICES)}.")
    if name == "padrao":
        chosen = os.environ.get("CAPTCHA_SERVICE", "").strip().lower()
        name = chosen or next((s for s in ENV if s in configured()), "")
        if not name:
            raise not_configured("padrao")
    if name != "ia" and name not in configured():
        raise not_configured(name)
    return name


def not_configured(name: str) -> PilotError:
    what = "Nenhum serviço de captcha foi configurado." if name == "padrao" else \
        f"O serviço de captcha {NAMES.get(name, name)} não foi configurado."
    return PilotError("CAPTCHA_NOT_CONFIGURED", what,
                      "Quem hospeda a habilidade não informou o endereço ou a chave desse serviço.",
                      "Peça para configurar o serviço (veja docs/overview.md, Captcha) ou escolha no passo outro "
                      "serviço, como ia (usa a sua Chave de IA).")


def _failed(name: str, why: str) -> PilotError:
    return PilotError("CAPTCHA_FAILED", f"O {NAMES.get(name, name)} não resolveu o captcha.", why[:300],
                      "Tente de novo (o site pode trocar a imagem); se repetir, confira o saldo e a chave do serviço.")


def _clean(text: Any) -> str:
    return TEXT_RE.sub("", str(text or ""))[:64]


async def _webhook(client: httpx.AsyncClient, image: str) -> str:
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("CAPTCHA_WEBHOOK_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = await client.post(os.environ["CAPTCHA_WEBHOOK_URL"].strip(), json={"imagem_base64": image}, headers=headers)
    if resp.status_code >= 400:
        raise _failed("webhook", f"O serviço respondeu com erro {resp.status_code}.")
    data = resp.json() if "json" in resp.headers.get("content-type", "") else {}
    text = data.get("texto") or data.get("text") if isinstance(data, dict) else ""
    if not text:
        raise _failed("webhook", "A resposta não trouxe o campo 'texto'.")
    return str(text)


async def _task(client: httpx.AsyncClient, name: str, image: str, sleep: Callable) -> str:
    base, key = TASK_API[name], os.environ[ENV[name][0]].strip()
    created = (await client.post(f"{base}/createTask", json={
        "clientKey": key, "task": {"type": "ImageToTextTask", "body": image}})).json()
    if created.get("errorId"):
        raise _failed(name, str(created.get("errorDescription") or created.get("errorCode") or "pedido recusado"))
    waited = 0.0
    while waited < MAX_WAIT_SECONDS:
        await sleep(POLL_SECONDS)
        waited += POLL_SECONDS
        result = (await client.post(f"{base}/getTaskResult", json={"clientKey": key,
                                                                    "taskId": created.get("taskId")})).json()
        if result.get("errorId"):
            raise _failed(name, str(result.get("errorDescription") or result.get("errorCode") or "erro"))
        if result.get("status") == "ready":
            return str((result.get("solution") or {}).get("text") or "")
    raise _failed(name, f"Sem resposta em {int(MAX_WAIT_SECONDS)} segundos.")


async def _deathbycaptcha(client: httpx.AsyncClient, image: str, sleep: Callable) -> str:
    auth = {"username": os.environ["DBC_USERNAME"].strip(), "password": os.environ["DBC_PASSWORD"].strip()}
    headers = {"Accept": "application/json"}
    resp = await client.post(DBC_API, data={**auth, "captchafile": f"base64:{image}"}, headers=headers)
    if resp.status_code in (401, 403):
        raise _failed("deathbycaptcha", "Usuário ou senha da conta recusados.")
    if resp.status_code >= 400:
        raise _failed("deathbycaptcha", f"O serviço respondeu com erro {resp.status_code}.")
    data = resp.json()
    waited = 0.0
    while not data.get("text") and waited < MAX_WAIT_SECONDS:
        await sleep(POLL_SECONDS)
        waited += POLL_SECONDS
        data = (await client.get(f"{DBC_API}/{data.get('captcha')}", headers=headers)).json()
    if not data.get("text"):
        raise _failed("deathbycaptcha", f"Sem resposta em {int(MAX_WAIT_SECONDS)} segundos.")
    return str(data["text"])


async def _ia(image: str, secret: Callable[[str], str], transport: Any) -> str:
    from webpilot_core.ai import ai_config, converse
    cfg = ai_config(secret)
    turn = await converse(cfg, "Você lê o texto de imagens de captcha.",
                          [{"role": "user", "image": image, "text": "Qual é o texto desta imagem de captcha? Responda "
                            "só com os caracteres, sem espaços nem explicação."}], transport=transport)
    if turn.refused or not turn.text:
        raise _failed("ia", "A IA não devolveu o texto da imagem.")
    return turn.text


async def solve(image_png: bytes, service: str, secret: Callable[[str], str] = lambda _n: "",
                transport: Any = None, sleep: Optional[Callable] = None) -> Dict[str, str]:
    """
    Read the text of a captcha image.

    @pattern Strategy / Adapter
    @governedBy AGENTS.md#segurança
    @preExecution ``image_png`` is the captcha element's picture; ``secret`` reads the person's keys (for ``ia``).
    @postExecution ``{"text", "service"}``; ``PilotError`` ``CAPTCHA_*`` (or ``AI_*`` for ``ia``) otherwise.
    """
    name = resolve_service(service)
    if not image_png or len(image_png) > MAX_IMAGE_BYTES:
        raise _failed(name, "A imagem do captcha está vazia ou grande demais: o seletor deve apontar a imagem.")
    image = base64.b64encode(image_png).decode("ascii")
    pause = sleep or asyncio.sleep
    if name == "ia":
        text = await _ia(image, secret, transport)
    else:
        try:
            async with httpx.AsyncClient(timeout=60, **({"transport": transport} if transport else {})) as client:
                if name == "webhook":
                    text = await _webhook(client, image)
                elif name == "deathbycaptcha":
                    text = await _deathbycaptcha(client, image, pause)
                else:
                    text = await _task(client, name, image, pause)
        except httpx.HTTPError as exc:
            raise _failed(name, f"Falha de rede ({type(exc).__name__}).") from None
        except ValueError:
            raise _failed(name, "A resposta do serviço não veio em JSON.") from None
    text = _clean(text)
    if not text:
        raise _failed(name, "O serviço devolveu o texto vazio.")
    return {"text": text, "service": name}
