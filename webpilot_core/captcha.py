# -*- coding: utf-8 -*-
"""
webpilot_core/captcha.py - Reads the text of an image captcha through the service the routine chose.

The credential of a service comes from the person's own ``CAPTCHA`` line (``service:credential``, joined by
``routine_settings.with_routine`` from the routine's service and the person's secret part) or from
the plugin host's environment variables; credentials are never logged nor returned. Services:

- ``webhook``: the company's own service, n8n style: ``POST {"imagem_base64": ...}`` with ``Authorization: Bearer``,
  answer ``{"texto": ...}`` (``CAPTCHA_WEBHOOK_URL``, ``CAPTCHA_WEBHOOK_TOKEN``);
- ``2captcha`` and ``anticaptcha``: ``ImageToTextTask`` (``TWOCAPTCHA_KEY``, ``ANTICAPTCHA_KEY``);
- ``deathbycaptcha``: image API (``DBC_USERNAME``, ``DBC_PASSWORD``);
- ``ia``: nexStudio's AI (contract 1.5), reading the image: tool calls, executions and the hosted Studio panel.

Person's key: ``webhook:https://...|TOKEN`` (token optional), ``2captcha:KEY``, ``anticaptcha:KEY``,
``deathbycaptcha:USER:PASSWORD`` or ``ia``. ``padrao`` is the person's service when they have the key; without it,
the host's ``CAPTCHA_SERVICE`` or the first configured of webhook, 2captcha, anticaptcha, deathbycaptcha. A service
named in the step uses the person's credential when their key is that service, else the host's. A webhook address
given by a person must be public (internal addresses are refused). A service that is missing or fails is an error: no other service is tried behind the person's back.
Only text-in-image captchas: challenges like reCAPTCHA or hCaptcha are not solved.
"""
import asyncio
import base64
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from webpilot_core.errors import PilotError
from webpilot_core.safe_http import resolve_public_async

PERSON_SECRET = "CAPTCHA"
Creds = Dict[str, str]

SERVICES = ("padrao", "webhook", "2captcha", "anticaptcha", "deathbycaptcha", "ia")
NAMES = {"webhook": "serviço da empresa", "2captcha": "2Captcha", "anticaptcha": "Anti-Captcha",
         "deathbycaptcha": "DeathByCaptcha", "ia": "IA do nexStudio"}
ENV = {"webhook": ("CAPTCHA_WEBHOOK_URL",), "2captcha": ("TWOCAPTCHA_KEY",), "anticaptcha": ("ANTICAPTCHA_KEY",),
       "deathbycaptcha": ("DBC_USERNAME", "DBC_PASSWORD")}
ALIASES = {"empresa": "webhook", "n8n": "webhook", "twocaptcha": "2captcha", "anti-captcha": "anticaptcha",
           "dbc": "deathbycaptcha"}
TASK_API = {"2captcha": "https://api.2captcha.com", "anticaptcha": "https://api.anti-captcha.com"}
DBC_API = "https://api.dbcapi.me/api/captcha"
POLL_SECONDS = 3.0
MAX_WAIT_SECONDS = 90.0
MAX_IMAGE_BYTES = 1_000_000
TEXT_RE = re.compile(r"\s+")


def configured() -> List[str]:
    """Services the plugin host configured (``ia`` is always offered: it uses the person's AI keys)."""
    return [name for name, keys in ENV.items() if all(os.environ.get(k, "").strip() for k in keys)] + ["ia"]


def _host(name: str) -> Creds:
    env = {k: os.environ.get(k, "").strip() for k in ("CAPTCHA_WEBHOOK_URL", "CAPTCHA_WEBHOOK_TOKEN", "TWOCAPTCHA_KEY",
                                                         "ANTICAPTCHA_KEY", "DBC_USERNAME", "DBC_PASSWORD")}
    return {"webhook": {"url": env["CAPTCHA_WEBHOOK_URL"], "token": env["CAPTCHA_WEBHOOK_TOKEN"]},
            "2captcha": {"key": env["TWOCAPTCHA_KEY"]}, "anticaptcha": {"key": env["ANTICAPTCHA_KEY"]},
            "deathbycaptcha": {"username": env["DBC_USERNAME"], "password": env["DBC_PASSWORD"]}}.get(name, {})


def person_key(value: str) -> Optional[Tuple[str, Creds]]:
    """The person's ``CAPTCHA`` key as ``(service, credentials)``; ``None`` when empty."""
    raw = (value or "").strip()
    if not raw:
        return None
    head, _, rest = raw.partition(":")
    name = ALIASES.get(head.strip().lower(), head.strip().lower())
    rest = rest.strip()
    creds: Creds = {}
    if name == "webhook":
        url, _, token = rest.partition("|")
        creds = {"url": url.strip(), "token": token.strip()}
    elif name in ("2captcha", "anticaptcha"):
        creds = {"key": rest}
    elif name == "deathbycaptcha":
        user, _, password = rest.partition(":")
        creds = {"username": user.strip(), "password": password}
    elif name != "ia":
        raise PilotError("CAPTCHA_SERVICE_UNKNOWN", f"O serviço de captcha '{name[:40]}' não existe.",
                         "O serviço escolhido não é um dos conhecidos.",
                         "Escolha o serviço no campo Captcha, no editor da rotina, e deixe em Segredos só a parte "
                         "secreta (Chave do Captcha).")
    if name != "ia" and not all(v for k, v in creds.items() if k != "token"):
        raise PilotError("CAPTCHA_NOT_CONFIGURED", f"A sua chave Captcha do {NAMES[name]} está incompleta.",
                         "Falta o endereço do webhook (editor da rotina) ou a parte secreta (Segredos).",
                         "No editor da rotina confira o serviço em Captcha e, no Webhook, o endereço; em Segredos > "
                         "Chave do Captcha escreva a chave (no DeathByCaptcha, usuario:senha).")
    return name, creds


def resolve(service: str, secret: Callable[[str], str] = lambda _n: "") -> Tuple[str, Creds, bool]:
    """The concrete service of a step, its credentials and whether they are the person's own."""
    name = (service or "padrao").strip().lower()
    if name not in SERVICES:
        raise PilotError("CAPTCHA_SERVICE_UNKNOWN", f"O serviço de captcha '{name[:40]}' não existe.",
                         "O passo Resolver Captcha aponta um serviço fora da lista.",
                         f"Use um destes: {', '.join(SERVICES)}.")
    own = person_key(secret(PERSON_SECRET) or "")
    if own and (name == "padrao" or own[0] == name):
        return own[0], own[1], True
    if name == "padrao":
        chosen = os.environ.get("CAPTCHA_SERVICE", "").strip().lower()
        name = chosen or next((s for s in ENV if s in configured()), "")
        if not name:
            raise not_configured("padrao")
    if name != "ia" and name not in configured():
        raise not_configured(name)
    return name, _host(name), False


def resolve_service(service: str, secret: Callable[[str], str] = lambda _n: "") -> str:
    return resolve(service, secret)[0]


def not_configured(name: str) -> PilotError:
    what = "Nenhum serviço de captcha foi configurado." if name == "padrao" else \
        f"O serviço de captcha {NAMES.get(name, name)} não foi configurado."
    return PilotError("CAPTCHA_NOT_CONFIGURED", what,
                      "Nem a rotina nem a configuração da habilidade trazem esse serviço.",
                      "Escolha o serviço no campo Captcha, no editor da rotina, e preencha a parte secreta em "
                      "Segredos > Chave do Captcha; ou escolha IA do nexStudio (ia).")


def _failed(name: str, why: str) -> PilotError:
    return PilotError("CAPTCHA_FAILED", f"O {NAMES.get(name, name)} não resolveu o captcha.", why[:300],
                      "Tente de novo (o site pode trocar a imagem); se repetir, confira o saldo e a chave do serviço.")


def _clean(text: Any) -> str:
    return TEXT_RE.sub("", str(text or ""))[:64]


async def _webhook(client: httpx.AsyncClient, image: str, creds: Creds) -> str:
    headers = {"Content-Type": "application/json"}
    if creds.get("token"):
        headers["Authorization"] = f"Bearer {creds['token']}"
    resp = await client.post(creds["url"], json={"imagem_base64": image}, headers=headers)
    if resp.status_code >= 400:
        raise _failed("webhook", f"O serviço respondeu com erro {resp.status_code}.")
    data = resp.json() if "json" in resp.headers.get("content-type", "") else {}
    text = data.get("texto") or data.get("text") if isinstance(data, dict) else ""
    if not text:
        raise _failed("webhook", "A resposta não trouxe o campo 'texto'.")
    return str(text)


async def _task(client: httpx.AsyncClient, name: str, image: str, creds: Creds, sleep: Callable) -> str:
    base, key = TASK_API[name], creds["key"]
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


async def _deathbycaptcha(client: httpx.AsyncClient, image: str, creds: Creds, sleep: Callable) -> str:
    auth = {"username": creds["username"], "password": creds["password"]}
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


async def _ia(image: str, model: Any, transport: Any) -> str:
    from webpilot_core.ai import ai_config, converse
    try:
        cfg = ai_config(model)
    except PilotError:
        raise PilotError("CAPTCHA_IA_NOT_AVAILABLE", "O serviço de captcha ia não está disponível aqui.",
                         "Ele usa a IA do nexStudio, que não veio neste pedido (nexStudio sem a IA da plataforma, ou "
                         "painel de habilidade que não foi instalada do GitHub).",
                         "Escolha no passo outro serviço (o da empresa, 2Captcha, Anti-Captcha ou DeathByCaptcha) "
                         "no campo Captcha do editor da rotina.") from None
    turn = await converse(cfg, "Você lê o texto de imagens de captcha.",
                          [{"role": "user", "image": image, "text": "Qual é o texto desta imagem de captcha? Responda "
                            "só com os caracteres, sem espaços nem explicação."}], transport=transport)
    if turn.refused or not turn.text:
        raise _failed("ia", "A IA não devolveu o texto da imagem.")
    return turn.text


async def solve(image_png: bytes, service: str, secret: Callable[[str], str] = lambda _n: "",
                transport: Any = None, sleep: Optional[Callable] = None, model: Any = None) -> Dict[str, str]:
    """
    Read the text of a captcha image.

    @pattern Strategy / Adapter
    @governedBy AGENTS.md#segurança
    @preExecution ``image_png`` is the captcha element's picture; ``secret`` reads the person's ``CAPTCHA`` key;
    ``model`` has ``model_url``/``model_token`` of nexStudio's AI (for ``ia``).
    @postExecution ``{"text", "service"}``; ``PilotError`` ``CAPTCHA_*`` (or ``AI_*`` for ``ia``) otherwise.
    """
    name, creds, own = resolve(service, secret)
    if not image_png or len(image_png) > MAX_IMAGE_BYTES:
        raise _failed(name, "A imagem do captcha está vazia ou grande demais: o seletor deve apontar a imagem.")
    image = base64.b64encode(image_png).decode("ascii")
    pause = sleep or asyncio.sleep
    if own and name == "webhook":
        await resolve_public_async(creds["url"])  # an address given by a person never reaches the internal network
    if name == "ia":
        text = await _ia(image, model, transport)
    else:
        try:
            async with httpx.AsyncClient(timeout=60, **({"transport": transport} if transport else {})) as client:
                if name == "webhook":
                    text = await _webhook(client, image, creds)
                elif name == "deathbycaptcha":
                    text = await _deathbycaptcha(client, image, creds, pause)
                else:
                    text = await _task(client, name, image, creds, pause)
        except httpx.HTTPError as exc:
            raise _failed(name, f"Falha de rede ({type(exc).__name__}).") from None
        except ValueError:
            raise _failed(name, "A resposta do serviço não veio em JSON.") from None
    text = _clean(text)
    if not text:
        raise _failed(name, "O serviço devolveu o texto vazio.")
    return {"text": text, "service": name}
