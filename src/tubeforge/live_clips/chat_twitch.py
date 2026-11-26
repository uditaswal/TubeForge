"""Read-only Twitch chat for the distinct-chatter trigger.

Protocol (Twitch documentation, https://dev.twitch.tv/docs/chat/irc/, read 26 Nov 2026): TLS IRC at
``irc.chat.twitch.tv:6697``; the documented login is ``PASS oauth:<user access token with chat:read>`` and ``NICK`` set to
that account's lowercase login. The documentation does not describe an anonymous login, so none is attempted: without a
token the source reports itself unavailable and the real connection is BLOCKED (never faked). The token is read from the
environment at connection time (``TUBEFORGE_TWITCH_CHAT_TOKEN`` and ``TUBEFORGE_TWITCH_CHAT_LOGIN``); it is never stored,
logged or put in a status. Capability ``twitch.tv/tags`` (with ``twitch.tv/commands``) supplies the message ``id``,
``user-id`` and ``tmi-sent-ts`` tags used for de-duplication, sender identity and timing. PING gets the same text back as PONG;
RECONNECT and a dropped connection reconnect with backoff and rejoin. Kick has no reader: it stays explicitly unavailable.

Only the sender id and a timestamp are kept (never message text), in a bounded window; one noisy user is still one
chatter because the detector counts distinct ids.
"""
from __future__ import annotations

import logging
import os
import re
import socket
import ssl
import threading
import time
from collections import OrderedDict, deque
from typing import Callable, Protocol
from urllib.parse import urlparse

log = logging.getLogger("tubeforge.live.chat")
HOST, PORT = "irc.chat.twitch.tv", 6697
MAX_LINE = 8192
SEEN_IDS = 4096


class Transport(Protocol):
    def readline(self, timeout: float) -> str | None: ...   # a line without the newline, None on timeout, "" when closed
    def send(self, line: str) -> None: ...
    def close(self) -> None: ...


class TlsTransport:
    def __init__(self, host: str = HOST, port: int = PORT, timeout: float = 15.0) -> None:
        raw = socket.create_connection((host, port), timeout=timeout)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        self.buffer = b""

    def readline(self, timeout: float) -> str | None:
        self.sock.settimeout(timeout)
        while b"\r\n" not in self.buffer:
            try:
                data = self.sock.recv(4096)
            except (socket.timeout, TimeoutError):
                return None
            if not data:
                return ""
            self.buffer += data
            if len(self.buffer) > MAX_LINE * 4:
                self.buffer = b""
                return None
        line, _, self.buffer = self.buffer.partition(b"\r\n")
        return line.decode("utf-8", "replace")[:MAX_LINE]

    def send(self, line: str) -> None:
        self.sock.sendall(line.encode("utf-8") + b"\r\n")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


_TAG_ESCAPES = {r"\:": ";", r"\s": " ", r"\\": "\\", r"\r": "\r", r"\n": "\n"}


def parse_line(line: str) -> dict:
    """``@tags :prefix COMMAND params :trailing`` -> {tags, prefix, command, params, trailing}."""
    tags: dict[str, str] = {}
    if line.startswith("@"):
        raw, _, line = line[1:].partition(" ")
        for part in raw.split(";"):
            key, _, value = part.partition("=")
            tags[key] = re.sub(r"\\[:s\\rn]", lambda m: _TAG_ESCAPES[m.group(0)], value)
    prefix = ""
    if line.startswith(":"):
        prefix, _, line = line[1:].partition(" ")
    trailing = None
    if " :" in line:
        line, _, trailing = line.partition(" :")
    parts = line.split()
    return {"tags": tags, "prefix": prefix, "command": parts[0] if parts else "", "params": parts[1:], "trailing": trailing}


def channel_from_ref(ref: str) -> str | None:
    """The lowercase channel login of a Twitch URL (twitch.tv/<login>), or None."""
    parsed = urlparse(ref if "//" in ref else "https://" + ref)
    if not (parsed.hostname or "").lower().endswith("twitch.tv"):
        return None
    login = parsed.path.strip("/").split("/")[0].lower()
    return login if re.fullmatch(r"[a-z0-9_]{3,25}", login) else None


class TwitchChatSource:
    """One channel's chat, read on a background thread. ``messages(start, end)`` answers on the recording's media timeline."""

    def __init__(self, channel: str, timeline: Callable[[], tuple[float, float] | None], *, connect: Callable[[], Transport] = TlsTransport,
                 credentials: Callable[[], tuple[str, str] | None] | None = None, clock: Callable[[], float] = time.time,
                 keep_seconds: float = 900.0, max_messages: int = 20_000, backoff: tuple[float, float] = (1.0, 30.0)) -> None:
        self.channel, self.timeline, self.connect, self.clock = channel, timeline, connect, clock  # timeline() -> (media base, wall start)
        self.credentials = credentials or env_credentials
        self.keep_seconds, self.backoff = keep_seconds, backoff
        self.rows: deque[tuple[float, str]] = deque(maxlen=max_messages)   # (wall time, user id)
        self.seen: OrderedDict[str, None] = OrderedDict()
        self.state, self.detail = "starting", "connecting"
        self.counts = {"messages": 0, "duplicates": 0, "dropped": 0, "reconnects": 0}
        self.lock, self.stop_event, self.thread = threading.Lock(), threading.Event(), None
        self.transport: Transport | None = None

    # -- status (never contains the token) ------------------------------------------------------------------------
    def available(self) -> tuple[bool, str]:
        if self.credentials() is None:
            return False, "Twitch chat needs a chat:read access token (TUBEFORGE_TWITCH_CHAT_TOKEN and TUBEFORGE_TWITCH_CHAT_LOGIN on the recorder); none is configured, so chat is not read"
        if self.state == "auth_failed":
            return False, "Twitch refused the chat token; renew it with the chat:read scope"
        return True, ""

    def status(self) -> dict:
        return {"state": self.state, "detail": self.detail, **self.counts}

    # -- lifecycle -----------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self.thread is None and self.credentials() is not None:
            self.thread = threading.Thread(target=self._run, name=f"twitch-chat-{self.channel}", daemon=True)
            self.thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self.stop_event.set()
        if self.transport is not None:
            self.transport.close()
        if self.thread is not None:
            self.thread.join(timeout)
        self.state, self.detail = "stopped", "stopped"

    def _run(self) -> None:
        delay = self.backoff[0]
        while not self.stop_event.is_set():
            creds = self.credentials()
            if creds is None:
                self.state, self.detail = "unavailable", "no chat token configured"
                return
            try:
                self.transport = self.connect()
                self.state, self.detail = "connecting", "logging in"
                self._login(self.transport, *creds)
                delay = self.backoff[0]
                reconnect = self._read(self.transport)
            except OSError as error:
                reconnect = True
                self.detail = f"connection problem ({type(error).__name__})"
            finally:
                if self.transport is not None:
                    self.transport.close()
            if not reconnect or self.stop_event.is_set():
                return
            self.state = "reconnecting"
            self.counts["reconnects"] += 1
            if self.stop_event.wait(delay):
                return
            delay = min(delay * 2, self.backoff[1])

    def _login(self, transport: Transport, token: str, login: str) -> None:
        transport.send(f"PASS oauth:{token.removeprefix('oauth:')}")
        transport.send(f"NICK {login.lower()}")
        transport.send("CAP REQ :twitch.tv/tags twitch.tv/commands")
        transport.send(f"JOIN #{self.channel}")

    def _read(self, transport: Transport) -> bool:
        """Read until the connection ends. True means reconnect, False means stop (bad credentials or asked to stop)."""
        while not self.stop_event.is_set():
            line = transport.readline(1.0)
            if line is None:
                continue
            if line == "":
                self.detail = "the connection closed"
                return True
            message = parse_line(line)
            command = message["command"]
            if command == "PING":
                transport.send("PONG :" + (message["trailing"] or "tmi.twitch.tv"))
            elif command == "RECONNECT":
                self.detail = "Twitch asked us to reconnect"
                return True
            elif command == "NOTICE" and "authentication failed" in (message["trailing"] or "").lower():
                self.state, self.detail = "auth_failed", "Twitch refused the chat token"
                return False
            elif command == "JOIN" or (command == "366"):
                self.state, self.detail = "reading", f"reading #{self.channel}"
            elif command == "PRIVMSG":
                if self.state != "reading":
                    self.state, self.detail = "reading", f"reading #{self.channel}"
                self._message(message["tags"])
        return False

    def _message(self, tags: dict[str, str]) -> None:
        mid, user = tags.get("id", ""), tags.get("user-id", "")
        if not mid or not user:
            return
        with self.lock:
            if mid in self.seen:
                self.counts["duplicates"] += 1
                return
            self.seen[mid] = None
            while len(self.seen) > SEEN_IDS:
                self.seen.popitem(last=False)
            try:
                wall = int(tags.get("tmi-sent-ts", "")) / 1000.0
            except ValueError:
                wall = self.clock()
            if len(self.rows) == self.rows.maxlen:
                self.counts["dropped"] += 1
            self.rows.append((wall, user))
            self.counts["messages"] += 1
            horizon = self.clock() - self.keep_seconds
            while self.rows and self.rows[0][0] < horizon:
                self.rows.popleft()

    # -- the detector's view -------------------------------------------------------------------------------------
    def messages(self, start: float, end: float) -> list[tuple[float, str]]:
        mapping = self.timeline()
        if mapping is None:
            return []
        base, wall_start = mapping
        with self.lock:
            rows = list(self.rows)
        return [(base + (wall - wall_start), user) for wall, user in rows if start <= base + (wall - wall_start) < end]


def env_credentials() -> tuple[str, str] | None:
    token, login = os.environ.get("TUBEFORGE_TWITCH_CHAT_TOKEN", "").strip(), os.environ.get("TUBEFORGE_TWITCH_CHAT_LOGIN", "").strip()
    return (token, login) if token and re.fullmatch(r"[A-Za-z0-9_]{3,25}", login) else None


class TwitchChatManager:
    """One source per recording; sources of recordings that are no longer recording are stopped (clean stop)."""

    def __init__(self, store, *, connect: Callable[[], Transport] = TlsTransport, credentials: Callable[[], tuple[str, str] | None] | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.store, self.connect, self.credentials, self.clock = store, connect, credentials, clock
        self.sources: dict[str, TwitchChatSource] = {}

    def source_for(self, recording: dict) -> TwitchChatSource | None:
        channel = channel_from_ref(recording["ref"])
        if channel is None:
            return None
        source = self.sources.get(recording["id"])
        if source is None:
            recording_id = recording["id"]

            def timeline() -> tuple[float, float] | None:
                snap = self.store.snapshot(recording_id)
                if not snap or snap.get("run_wall_start") is None:
                    return None
                return float(snap["run_media_base"]), float(snap["run_wall_start"])
            source = TwitchChatSource(channel, timeline, connect=self.connect, credentials=self.credentials, clock=self.clock)
            self.sources[recording_id] = source
        source.start()
        return source

    def prune(self, active_ids: set[str]) -> None:
        for recording_id in [r for r in self.sources if r not in active_ids]:
            self.sources.pop(recording_id).stop()

    def stop_all(self) -> None:
        self.prune(set())
