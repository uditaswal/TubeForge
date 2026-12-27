"""The dashboard port answers plain HTTP and HTTPS and forwards both to the web app."""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import shutil
import socket
import ssl

import pytest

SPEC = importlib.util.spec_from_file_location("https_loopback", Path(__file__).resolve().parents[1] / "scripts" / "https_loopback.py")
front = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(front)


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")
def test_one_port_serves_http_and_https(tmp_path: Path) -> None:
    async def upstream(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        line = await reader.readline()
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(line), line))
        await writer.drain()
        writer.close()

    async def run() -> list[bytes]:
        cert, key = front.certificate(tmp_path / "tls")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        app = await asyncio.start_server(upstream, "127.0.0.1", 0)
        listener = socket.create_server(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        task = asyncio.create_task(front.forward(listener, context, app.sockets[0].getsockname()[:2]))
        replies = []
        for tls in (None, ssl.create_default_context(cafile=str(cert))):
            reader, writer = await asyncio.open_connection("127.0.0.1", port, ssl=tls, server_hostname="localhost" if tls else None)
            writer.write(b"GET /login HTTP/1.1\r\n")
            await writer.drain()
            replies.append(await asyncio.wait_for(reader.read(), timeout=10))
            writer.close()
        task.cancel()
        app.close()
        listener.close()
        return replies

    for reply in asyncio.run(run()):
        assert reply.startswith(b"HTTP/1.1 200") and b"GET /login" in reply
