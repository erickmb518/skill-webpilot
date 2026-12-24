# -*- coding: utf-8 -*-
"""tests/test_routine_settings.py - Captcha and proxy: the visible part in the routine, the secret part in Segredos."""
import asyncio

import pytest

from webpilot_core import captcha
from webpilot_core.errors import PilotError
from webpilot_core.proxy import proxy_from
from webpilot_core.routine_settings import with_routine


def secrets(**values: str):
    return lambda name: values.get(name, "")


def test_routine_service_joins_the_secret_part() -> None:
    read = with_routine({"captcha_service": "2captcha"}, secrets(CAPTCHA="CHAVE123"))
    assert captcha.person_key(read("CAPTCHA")) == ("2captcha", {"key": "CHAVE123"})
    read = with_routine({"captcha_service": "deathbycaptcha"}, secrets(CAPTCHA="ana:s3nha"))
    assert captcha.person_key(read("CAPTCHA")) == ("deathbycaptcha", {"username": "ana", "password": "s3nha"})
    read = with_routine({"captcha_service": "webhook", "captcha_webhook": "https://n8n.exemplo.com/w"},
                        secrets(CAPTCHA="tok"))
    assert captcha.person_key(read("CAPTCHA")) == ("webhook", {"url": "https://n8n.exemplo.com/w", "token": "tok"})
    assert with_routine({"captcha_service": "ia"}, secrets(CAPTCHA="ignorada"))("CAPTCHA") == "ia"
    # the old full line pasted in Segredos keeps only the secret part
    read = with_routine({"captcha_service": "anticaptcha"}, secrets(CAPTCHA="anticaptcha:K9"))
    assert captcha.person_key(read("CAPTCHA")) == ("anticaptcha", {"key": "K9"})


def test_without_a_service_only_an_old_full_line_counts_and_a_bare_key_is_never_parsed() -> None:
    assert with_routine({}, secrets(CAPTCHA="2captcha:K1"))("CAPTCHA") == "2captcha:K1"
    assert with_routine({}, secrets(CAPTCHA="CHAVESOLTA123"))("CAPTCHA") == ""  # would end in an error quoting it
    with pytest.raises(PilotError) as err:  # nothing configured on the host either
        captcha.resolve_service("padrao", with_routine({}, secrets(CAPTCHA="CHAVESOLTA123")))
    assert "CHAVESOLTA123" not in str(err.value) + err.value.why + err.value.fix


def test_missing_secret_part_is_reported_without_the_values() -> None:
    read = with_routine({"captcha_service": "2captcha"}, secrets())
    with pytest.raises(PilotError) as err:
        captcha.person_key(read("CAPTCHA"))
    assert err.value.code == "CAPTCHA_NOT_CONFIGURED" and "Segredos" in err.value.fix


def test_proxy_address_from_the_routine_and_password_from_segredos() -> None:
    async def allow(_proxy):  # the public-address check is covered in test_proxy
        return None

    read = with_routine({"proxy_url": "http://joao@proxy.exemplo.com:3128"}, secrets(WEB_PROXY_PASSWORD="p@ss"))
    proxy = asyncio.run(proxy_from(read, check=allow))
    assert proxy is not None and proxy.username == "joao" and proxy.password == "p@ss" and proxy.port == 3128
    assert asyncio.run(proxy_from(with_routine({}, secrets(WEB_PROXY="http://x@old:1")), check=allow)) is None
    with pytest.raises(PilotError) as err:
        asyncio.run(proxy_from(with_routine({}, secrets(WEB_PROXY_PASSWORD="p")), check=allow))
    assert "campo Proxy" in err.value.why
