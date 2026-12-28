#!/usr/bin/env python3
"""The dashboard's loopback port: one port that answers both plain HTTP and HTTPS, forwarded to the web app.

Compose runs it as the `front` service on 127.0.0.1:62065. http://127.0.0.1:62065 stays the dashboard (and the
Google callback); https://localhost:62065 exists for callbacks that must be HTTPS (Instagram). The first byte of
a connection tells the two apart. The certificate is self-signed (the browser warns once); its key stays in
data/tls, mode 0600, never committed.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import socket
import ssl
import subprocess

FOLDER = Path(__file__).resolve().parents[1] / "data" / "tls"
TLS_HANDSHAKE = b"\x16"


def certificate(folder: Path = FOLDER) -> tuple[Path, Path]:
    cert, key = folder / "localhost.crt", folder / "localhost.key"
    if not (cert.is_file() and key.is_file()):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.umask(0o077)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365", "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1", "-keyout", str(key), "-out", str(cert)],
                       check=True, capture_output=True, timeout=60)
    return cert, key


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, ssl.SSLError):
        pass
    finally:
        writer.close()


async def first_byte(connection: socket.socket) -> bytes:
    """Look at the first byte without taking it off the socket."""
    loop = asyncio.get_running_loop()
    ready: asyncio.Future[None] = loop.create_future()
    loop.add_reader(connection.fileno(), lambda: ready.done() or ready.set_result(None))
    try:
        await asyncio.wait_for(ready, timeout=30)
    finally:
        loop.remove_reader(connection.fileno())
    return connection.recv(1, socket.MSG_PEEK)


async def serve(connection: socket.socket, context: ssl.SSLContext, target: tuple[str, int]) -> None:
    loop = asyncio.get_running_loop()
    try:
        first = await first_byte(connection)
        if not first:
            connection.close()
            return
        client_reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(client_reader)
        transport, _ = await loop.connect_accepted_socket(lambda: protocol, connection, ssl=context if first == TLS_HANDSHAKE else None)
    except (OSError, asyncio.TimeoutError):
        connection.close()
        return
    client_writer = asyncio.StreamWriter(transport, protocol, client_reader, loop)
    try:
        reader, writer = await asyncio.open_connection(*target)
    except OSError:
        client_writer.close()
        return
    await asyncio.gather(pipe(client_reader, writer), pipe(reader, client_writer))


async def forward(listener: socket.socket, context: ssl.SSLContext, target: tuple[str, int]) -> None:
    loop = asyncio.get_running_loop()
    listener.setblocking(False)
    tasks: set[asyncio.Task[None]] = set()
    while True:
        connection, _ = await loop.sock_accept(listener)
        task = loop.create_task(serve(connection, context, target))
        tasks.add(task)
        task.add_done_callback(tasks.discard)


async def main() -> None:
    cert, key = certificate()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    listen = (os.environ.get("TUBEFORGE_FRONT_HOST", "127.0.0.1"), int(os.environ.get("TUBEFORGE_FRONT_PORT", "62065")))
    target = (os.environ.get("TUBEFORGE_FRONT_TARGET_HOST", "web"), int(os.environ.get("TUBEFORGE_FRONT_TARGET_PORT", "8080")))
    listener = socket.create_server(listen)
    print(f"http and https on {listen[0]}:{listen[1]} -> {target[0]}:{target[1]}", flush=True)
    await forward(listener, context, target)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
