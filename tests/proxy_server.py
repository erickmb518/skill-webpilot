# -*- coding: utf-8 -*-
"""
tests/proxy_server.py - A small HTTP proxy for tests: answers plain-HTTP requests (absolute form) and ``CONNECT``
tunnels (the browser tunnels everything) with a fixed site, optionally asks for a user and password (407), and records
what went through it.
"""
import asyncio
import base64
import threading
from typing import List, Optional, Tuple

SITE = b"<html><head><title>Pela Empresa</title></head><body><h1>Acesso pela rede da empresa</h1></body></html>"


class TestProxy:
    """Runs on 127.0.0.1 in a thread of its own; ``seen`` lists the request lines it received."""

    __test__ = False  # a helper, not a test class

    def __init__(self, auth: Optional[Tuple[str, str]] = None) -> None:
        self.auth = auth
        self.seen: List[str] = []
        self.port = 0
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._server: Optional[asyncio.AbstractServer] = None

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            writer.close()
            return
        line, *rest = head.split("\r\n")
        headers = {k.strip().lower(): v.strip() for k, _, v in (h.partition(":") for h in rest if h)}
        self.seen.append(line)
        if self.auth:
            expected = "Basic " + base64.b64encode(f"{self.auth[0]}:{self.auth[1]}".encode()).decode()
            if headers.get("proxy-authorization") != expected:
                writer.write(b"HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"t\"\r\n"
                             b"Content-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                writer.close()
                return
        if line.startswith("CONNECT "):  # tunnel: the "site" answers inside it, as plain HTTP
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            try:
                inner = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                writer.close()
                return
            self.seen.append("tunnel " + inner.split("\r\n")[0])
            line = inner.split("\r\n")[0]
        if " /pular " in line or line.endswith("/pular HTTP/1.1"):  # the "site" redirects to the loopback
            writer.write(b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:8000/interno\r\nContent-Length: 0\r\n"
                         b"Connection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: "
                     + str(len(SITE)).encode() + b"\r\nConnection: close\r\n\r\n" + SITE)
        await writer.drain()
        writer.close()

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)

        async def start() -> None:
            self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
            self.port = self._server.sockets[0].getsockname()[1]
            self._ready.set()

        self._loop.run_until_complete(start())
        self._loop.run_forever()

    def __enter__(self) -> "TestProxy":
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(5)
        return self

    def __exit__(self, *exc: object) -> None:
        if self._server is not None:
            self._loop.call_soon_threadsafe(self._server.close)
        self._loop.call_soon_threadsafe(self._loop.stop)
