# -*- coding: utf-8 -*-
"""
tests/test_safe_http.py - The public-address guard: internal names, private IPs, redirects, data: pages and limits.
"""
import asyncio

import httpx
import pytest

from webpilot_core.errors import PilotError
from webpilot_core.http_session import safe_get
from webpilot_core.safe_http import decode_data_url, normalize_url, resolve_public, set_resolver
from tests.fakes import data_url


@pytest.fixture(autouse=True)
def public_dns():
    answers = {"site.exemplo.com": ["93.184.216.34"], "interno.exemplo.com": ["10.0.0.7"],
               "ipv6.exemplo.com": ["::ffff:127.0.0.1"]}
    set_resolver(lambda host, port: answers.get(host, [host]))
    yield
    set_resolver(None)


@pytest.mark.parametrize("url", ["http://localhost/", "https://postgres.omnichat.svc.cluster.local:5432",
                                 "ftp://site.exemplo.com/a", "https://user:senha@site.exemplo.com/",
                                 "http://intranet/", "file:///etc/passwd", "https://app.internal/x"])
def test_normalize_refuses_non_public_without_dns(url: str) -> None:
    with pytest.raises(PilotError) as exc:
        normalize_url(url)
    assert exc.value.code == "URL_NOT_ALLOWED"


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://10.1.2.3/", "http://169.254.169.254/latest",
                                 "https://interno.exemplo.com/", "https://ipv6.exemplo.com/", "http://[::1]/"])
def test_resolve_refuses_private_and_loopback(url: str) -> None:
    with pytest.raises(PilotError) as exc:
        resolve_public(url)
    assert exc.value.code == "URL_NOT_ALLOWED"


def test_resolve_accepts_public_and_defaults_to_https() -> None:
    target = resolve_public("site.exemplo.com/produtos")
    assert target.url == "https://site.exemplo.com/produtos" and target.ip == "93.184.216.34" and target.port == 443


def test_data_url_text_only_and_limited() -> None:
    page = decode_data_url(data_url("<h1>Olá</h1>"))
    assert page.text() == "<h1>Olá</h1>" and page.content_type == "text/html"
    with pytest.raises(PilotError):
        decode_data_url("data:image/png;base64,iVBORw0KGgo=")
    with pytest.raises(PilotError) as exc:
        decode_data_url("data:text/html," + "a" * (600 * 1024))
    assert exc.value.code == "CONTENT_TOO_LARGE"


def test_get_pins_checked_ip_and_keeps_host_header() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers["host"]))
        return httpx.Response(200, html="<title>Ok</title>", headers={"content-type": "text/html; charset=utf-8"})

    got = asyncio.run(safe_get("https://site.exemplo.com/a?b=1", max_bytes=1000, truncate=True,
                               transport=httpx.MockTransport(handler)))
    assert seen == [("https://93.184.216.34/a?b=1", "site.exemplo.com")]
    assert got.final_url == "https://site.exemplo.com/a?b=1" and "Ok" in got.text()


def test_redirect_to_private_address_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://10.0.0.5/admin"})

    with pytest.raises(PilotError) as exc:
        asyncio.run(safe_get("https://site.exemplo.com/", max_bytes=1000, truncate=True,
                             transport=httpx.MockTransport(handler)))
    assert exc.value.code == "URL_NOT_ALLOWED"


def test_file_over_limit_is_refused_page_over_limit_is_cut() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5000, headers={"content-type": "text/html"})

    transport = httpx.MockTransport(handler)
    page = asyncio.run(safe_get("https://site.exemplo.com/", max_bytes=1000, truncate=True, transport=transport))
    assert page.truncated and len(page.content) == 1000
    with pytest.raises(PilotError) as exc:
        asyncio.run(safe_get("https://site.exemplo.com/", max_bytes=1000, truncate=False, transport=transport))
    assert exc.value.code == "CONTENT_TOO_LARGE"


def test_http_error_is_site_unreachable() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(404))
    with pytest.raises(PilotError) as exc:
        asyncio.run(safe_get("https://site.exemplo.com/x", max_bytes=1000, truncate=True, transport=transport))
    assert exc.value.code == "SITE_UNREACHABLE"
