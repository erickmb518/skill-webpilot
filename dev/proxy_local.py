# -*- coding: utf-8 -*-
"""
dev/proxy_local.py - A small proxy to run on YOUR computer, so the Web Pilot test browser leaves through your own
internet connection. Only the Python standard library; nothing to install.

    python3 proxy_local.py                 # listens on 127.0.0.1:3128 and prints the password
    coder ssh dev1 -R 3128:127.0.0.1:3128  # in another terminal: takes it to the workspace

Safety:
- Listens only on 127.0.0.1: nobody on your network reaches it; only the tunnel does.
- Asks for a password (user ``webpilot``), new on every start unless ``--senha`` is given.
- Refuses internal destinations (your home or office network, localhost, link-local): a routine can never reach
  your network through it. Tunnels only to ports 443 and 80.
- Logs only ``host:port`` of each connection, never content (HTTPS stays encrypted end to end).

Stop it with Ctrl+C; without it running the Web Pilot gives ``PROXY_FAILED`` and never goes direct.
"""
import argparse
import asyncio
import base64
import ipaddress
import secrets
import socket
import sys
from typing import Optional, Tuple
from urllib.parse import urlsplit

USER = "webpilot"
PORTS = (443, 80)


def _public_ip(host: str, port: int) -> str:
    """Resolve ``host`` and return a public address; raise ``ValueError`` for any internal one."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [info[4][0] for info in infos]
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError(f"destino interno recusado: {host}")
    if not addresses:
        raise ValueError(f"nome sem endereço: {host}")
    return addresses[0]


class LocalProxy:
    def __init__(self, password: str) -> None:
        self.expected = "Basic " + base64.b64encode(f"{USER}:{password}".encode()).decode()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 30)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError):
            writer.close()
            return
        lines = head.decode("latin-1").split("\r\n")
        method, target, version = (lines[0].split(" ") + ["", "", ""])[:3]
        headers = [line for line in lines[1:] if line]
        auth = next((h.split(":", 1)[1].strip() for h in headers if h.lower().startswith("proxy-authorization:")), "")
        if not secrets.compare_digest(auth, self.expected):
            await self._answer(writer, "407 Proxy Authentication Required", 'Proxy-Authenticate: Basic realm="webpilot"')
            return
        try:
            host, port, first = self._destination(method, target, version, headers)
            address = await asyncio.get_running_loop().run_in_executor(None, _public_ip, host, port)
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(address, port), 15)
        except ValueError as exc:
            print(f"recusado: {exc}", flush=True)
            await self._answer(writer, "403 Forbidden")
            return
        except (OSError, asyncio.TimeoutError):
            await self._answer(writer, "502 Bad Gateway")
            return
        print(f"{method} {host}:{port}", flush=True)
        if first is None:
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        else:
            up_writer.write(first)
        await asyncio.gather(self._pipe(reader, up_writer), self._pipe(up_reader, writer))

    @staticmethod
    def _destination(method: str, target: str, version: str, headers: list) -> Tuple[str, int, Optional[bytes]]:
        """(host, port, request to send upstream or None for a tunnel); ``ValueError`` when refused."""
        if method == "CONNECT":
            host, _, port_text = target.rpartition(":")
            port = int(port_text) if port_text.isdigit() else 0
            if port not in PORTS:
                raise ValueError(f"porta recusada: {target}")
            return host.strip("[]"), port, None
        parts = urlsplit(target)
        if parts.scheme != "http" or not parts.hostname:
            raise ValueError(f"pedido recusado: {method} {target[:80]}")
        port = parts.port or 80
        if port not in PORTS:
            raise ValueError(f"porta recusada: {parts.hostname}:{port}")
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        kept = [h for h in headers if not h.lower().startswith(("proxy-", "connection:"))]
        request = "\r\n".join([f"{method} {path} {version}", *kept, "Connection: close", "", ""])
        return parts.hostname, port, request.encode("latin-1")

    @staticmethod
    async def _pipe(source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
        try:
            while True:
                chunk = await source.read(65536)
                if not chunk:
                    break
                target.write(chunk)
                await target.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            try:
                target.close()
            except (ConnectionError, OSError):
                pass

    @staticmethod
    async def _answer(writer: asyncio.StreamWriter, status: str, extra: str = "") -> None:
        writer.write(f"HTTP/1.1 {status}\r\n{extra + chr(13) + chr(10) if extra else ''}Content-Length: 0\r\n"
                     f"Connection: close\r\n\r\n".encode())
        try:
            await writer.drain()
        finally:
            writer.close()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Proxy local para o Web Pilot (só 127.0.0.1).")
    parser.add_argument("--porta", type=int, default=3128)
    parser.add_argument("--senha", default="", help="senha fixa (padrão: uma nova a cada início)")
    args = parser.parse_args()
    password = args.senha or secrets.token_urlsafe(12)
    server = await asyncio.start_server(LocalProxy(password).handle, "127.0.0.1", args.porta)
    print(f"Proxy local no ar em 127.0.0.1:{args.porta}. No Web Pilot, preencha:")
    print(f"  Proxy da Empresa: http://{USER}@127.0.0.1:{args.porta}")
    print(f"  Senha do Proxy:   {password}")
    print("Deixe esta janela aberta; Ctrl+C para parar.", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
