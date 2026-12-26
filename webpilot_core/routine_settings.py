# -*- coding: utf-8 -*-
"""
webpilot_core/routine_settings.py - Captcha and proxy of a routine: the visible part in the editor, the secret part in
Segredos.

The routine keeps what is not secret (``options.captcha_service``, ``options.captcha_webhook``, ``options.proxy_url``);
the person keeps the secret part in Segredos (``CAPTCHA``: the key, ``usuario:senha`` or the webhook token;
``WEB_PROXY_PASSWORD``: the proxy password). ``with_routine`` joins both into the readers ``captcha`` and ``proxy``
already use, so a routine never stores a key and a key never appears on the editor.

Routines from before 0.9.4 (no ``captcha_service``) still read a full ``CAPTCHA`` line (``2captcha:KEY``); a bare
key without a service chosen in the routine is ignored, never parsed (it would end in an error that quotes it).
"""
from typing import Any, Callable, Dict, Optional

# Where a routine runs (``options.run_on``, docs/formato-rotina.md). ``browser_extension`` routines need the person's
# own session and run in her tab through the Navegação Auxiliada extension; the server refuses them (RUNS_IN_EXTENSION).
RUN_ON = {"server": "Servidor", "browser_extension": "Navegador da Pessoa"}
EXTENSION_FORBIDDEN_ACTIONS = ("solve_captcha",)  # the captcha secret lives in Segredos and never reaches the extension

CAPTCHA_SERVICES: Dict[str, str] = {
    "": "Da Habilidade",
    "webhook": "Empresa (Webhook)",
    "2captcha": "2Captcha",
    "anticaptcha": "Anti-Captcha",
    "deathbycaptcha": "DeathByCaptcha",
    "ia": "IA do nexStudio",
}
_OLD_LINE_HEADS = ("webhook:", "2captcha:", "anticaptcha:", "deathbycaptcha:", "empresa:", "n8n:", "twocaptcha:",
                   "anti-captcha:", "dbc:")

Reader = Callable[[str], str]


def _read(secret: Optional[Reader], name: str) -> str:
    try:
        return str((secret(name) if secret else "") or "").strip()
    except Exception:  # noqa: BLE001 - secret not sent in this call
        return ""


def _captcha_line(options: Dict[str, Any], secret: Optional[Reader]) -> str:
    service = str(options.get("captcha_service") or "").strip()
    raw = _read(secret, "CAPTCHA")
    if not service:  # "Da Habilidade": only a full line from before 0.9.4 is the person's own
        return raw if raw.lower() == "ia" or raw.lower().startswith(_OLD_LINE_HEADS) else ""
    if service == "ia":
        return "ia"
    if raw.lower().startswith(f"{service}:"):  # someone pasted the old full line: keep only the secret part
        raw = raw[len(service) + 1:].strip()
    if service == "webhook":
        return f"webhook:{str(options.get('captcha_webhook') or '').strip()}|{raw}"
    return f"{service}:{raw}"


def with_routine(options: Optional[Dict[str, Any]], secret: Optional[Reader]) -> Reader:
    """
    The person's secrets as ``captcha`` and ``proxy`` read them, completed by the routine's visible settings.

    @pattern Adapter
    @governedBy docs/overview.md#captcha
    @preExecution ``options`` is the routine's ``options`` (schema-checked); ``secret`` reads Segredos of this call.
    @postExecution ``CAPTCHA`` and ``WEB_PROXY`` built from the routine plus the secret part; other names untouched.
    """
    opts = dict(options or {})

    def read(name: str) -> str:
        if name == "CAPTCHA":
            return _captcha_line(opts, secret)
        if name == "WEB_PROXY":
            return str(opts.get("proxy_url") or "").strip()
        return _read(secret, name)

    return read
