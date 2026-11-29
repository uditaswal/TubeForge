"""Twitch chat reader against protocol fixtures (no network). A real connection needs a chat:read token and is BLOCKED here."""
from __future__ import annotations

import threading
import time

import pytest

from test_live_triggers import LIMITS, seed, world  # noqa: F401
from tubeforge.live_clips import analysis as analysis_module
from tubeforge.live_clips.analysis import AnalysisWorker, ChatSpikeDetector
from tubeforge.live_clips.chat_twitch import TwitchChatManager, TwitchChatSource, channel_from_ref, parse_line

TOKEN = "s3cret-token-value"
CREDS = lambda: (TOKEN, "tubeforgebot")  # noqa: E731


def privmsg(mid, user, at_ms, text="hi"):
    return f"@id={mid};user-id={user};tmi-sent-ts={at_ms};display-name=X :x!x@x.tmi.twitch.tv PRIVMSG #chan :{text}"


class FakeTransport:
    def __init__(self, lines, end=True):
        self.lines, self.sent, self.closed, self.end = list(lines), [], False, end

    def readline(self, timeout):
        if self.lines:
            return self.lines.pop(0)
        if self.end:
            return ""                      # the server closed the connection
        time.sleep(0.02)
        return None

    def send(self, line):
        self.sent.append(line)

    def close(self):
        self.closed = True


def wait(condition, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def source(transports, **kwargs):
    queue = list(transports)
    made = []

    def connect():
        transport = queue.pop(0) if queue else FakeTransport([], end=False)
        made.append(transport)
        return transport
    chat = TwitchChatSource("chan", lambda: (0.0, 1000.0), connect=connect, credentials=kwargs.pop("credentials", CREDS), backoff=(0.01, 0.02), clock=lambda: 1100.0, **kwargs)
    return chat, made


def seed_twitch(store, database, prefs, segments=30):
    from tubeforge.live_clips.creators import CreatorStore
    url = "https://www.twitch.tv/chan"
    creator = CreatorStore(database.session_factory, store).create("u1", "Creator", url, prefs=prefs)
    view = store.create_recording("u1", url, "twitch", "Live", creator_id=creator["id"], origin="monitor", limits=LIMITS)
    claim = store.claim_recordings("r", 30)[0]
    for seq in range(segments):
        assert store.register_segment(claim, "r", seq=seq, filename=f"seg-{seq:06d}.ts", start_offset=seq * 2.0, duration=2.0, size_bytes=1)
    store.fenced(claim, "r", state="recording", run_wall_start=store.clock() - segments * 2.0, run_media_base=0.0)
    return view["id"], claim


def test_irc_lines_and_channel_names_parse():
    message = parse_line(r"@id=a1;user-id=7;tmi-sent-ts=1700000000123;display-name=A\sB :a!a@a.tmi.twitch.tv PRIVMSG #chan :hello there")
    assert message["command"] == "PRIVMSG" and message["tags"]["id"] == "a1" and message["tags"]["display-name"] == "A B" and message["trailing"] == "hello there"
    assert parse_line("PING :tmi.twitch.tv")["trailing"] == "tmi.twitch.tv"
    assert channel_from_ref("https://www.twitch.tv/SomeStreamer") == "somestreamer" and channel_from_ref("twitch.tv/abc_123/videos") == "abc_123"
    assert channel_from_ref("https://kick.com/x") is None and channel_from_ref("https://twitch.tv/") is None


def test_login_uses_the_documented_sequence_and_the_token_never_appears_in_status():
    chat, made = source([FakeTransport([":tmi.twitch.tv 366 bot #chan :End of /NAMES list"], end=False)])
    chat.start()
    assert wait(lambda: chat.state == "reading")
    assert made[0].sent == [f"PASS oauth:{TOKEN}", "NICK tubeforgebot", "CAP REQ :twitch.tv/tags twitch.tv/commands", "JOIN #chan"]
    assert TOKEN not in repr(chat.status()) and TOKEN not in chat.available()[1]
    chat.stop()


def test_ping_gets_the_same_text_back_and_duplicate_message_ids_count_once():
    lines = ["PING :tmi.twitch.tv", privmsg("m1", "10", 1_005_000), privmsg("m1", "10", 1_005_000), privmsg("m2", "11", 1_006_000)]
    chat, made = source([FakeTransport(lines, end=False)])
    chat.start()
    assert wait(lambda: chat.counts["messages"] == 2)
    assert "PONG :tmi.twitch.tv" in made[0].sent and chat.counts["duplicates"] == 1
    assert [round(t, 1) for t, _ in chat.messages(0.0, 100.0)] == [5.0, 6.0]       # wall 1005 s with wall start 1000 s -> media 5 s
    chat.stop()


def test_one_noisy_user_is_not_a_crowd_but_many_different_users_are():
    spam = [privmsg(f"s{i}", "666", 1_020_000 + i * 100) for i in range(60)]                  # one user, 60 messages in 6 s
    crowd = [privmsg(f"c{i}", str(100 + i), 1_040_000 + i * 300) for i in range(15)]           # 15 different users in 4.5 s
    chat, _ = source([FakeTransport(spam + crowd, end=False)])
    chat.start()
    assert wait(lambda: chat.counts["messages"] == 75)
    spiky = ChatSpikeDetector(chat, 8, 10, 60).feed(80.0, 0.0)
    assert len(spiky) == 1 and 36 <= spiky[0].time <= 46 and "different chatters" in spiky[0].reason     # only the crowd
    only_spam, _ = source([FakeTransport(spam, end=False)])
    only_spam.start()
    assert wait(lambda: only_spam.counts["messages"] == 60)
    assert ChatSpikeDetector(only_spam, 8, 10, 60).feed(80.0, 0.0) == []
    chat.stop(); only_spam.stop()


def test_reconnect_after_the_server_asks_or_drops_rejoins_and_keeps_reading():
    first = FakeTransport([privmsg("a", "1", 1_001_000), "RECONNECT"])
    second = FakeTransport([privmsg("b", "2", 1_002_000)], end=False)
    chat, made = source([first, second])
    chat.start()
    assert wait(lambda: chat.counts["messages"] == 2 and chat.counts["reconnects"] >= 1)
    assert first.closed and "JOIN #chan" in second.sent and second.sent[0].startswith("PASS oauth:")
    assert chat.counts["duplicates"] == 0
    chat.stop()


def test_the_backlog_is_bounded_and_dropped_messages_are_counted():
    lines = [privmsg(f"m{i}", str(i), 1_000_000 + i) for i in range(200)]
    chat, _ = source([FakeTransport(lines, end=False)], max_messages=50)
    chat.start()
    assert wait(lambda: chat.counts["messages"] == 200)
    assert len(chat.rows) == 50 and chat.counts["dropped"] == 150
    chat.stop()


def test_a_refused_token_stops_cleanly_and_is_reported_as_blocked():
    chat, made = source([FakeTransport([":tmi.twitch.tv NOTICE * :Login authentication failed"])])
    chat.start()
    assert wait(lambda: chat.state == "auth_failed")
    assert wait(lambda: not chat.thread.is_alive()) and len(made) == 1            # no reconnect loop on bad credentials
    ok, why = chat.available()
    assert not ok and "chat:read" in why and TOKEN not in why


def test_without_a_token_nothing_connects_and_the_reason_is_plain():
    def never():
        raise AssertionError("must not connect without credentials")
    chat = TwitchChatSource("chan", lambda: (0.0, 0.0), connect=never, credentials=lambda: None)
    chat.start()
    ok, why = chat.available()
    assert not ok and "chat:read" in why and "TUBEFORGE_TWITCH_CHAT_TOKEN" in why and chat.thread is None


def test_stop_joins_the_thread_and_closes_the_connection():
    transport = FakeTransport([], end=False)
    chat, _ = source([transport])
    chat.start()
    assert wait(lambda: chat.state in {"connecting", "reading"} or chat.thread.is_alive())
    chat.stop()
    assert transport.closed and not chat.thread.is_alive() and chat.state == "stopped"


def test_the_analysis_worker_reads_twitch_chat_and_prunes_finished_recordings(world, monkeypatch):
    store, database, tmp = world
    crowd = [privmsg(f"c{i}", str(100 + i), 0) for i in range(15)]
    # the recording's wall start is clock - 60 s; place the crowd 40 s into the media timeline
    wall_start = store.clock() - 60.0
    lines = [privmsg(f"c{i}", str(100 + i), int((wall_start + 40 + i * 0.3) * 1000)) for i in range(15)]
    transport = FakeTransport(lines, end=False)
    manager = TwitchChatManager(store, connect=lambda: transport, credentials=CREDS, clock=store.clock)
    rid, claim = seed_twitch(store, database, {"auto": {"chat": {"enabled": True, "distinct": 8, "window_seconds": 10}}})
    worker = AnalysisWorker(store, twitch=manager)
    assert wait(lambda: (worker.tick(), manager.sources and manager.sources[rid].counts["messages"] == 15)[1], 8.0)
    worker.tick()
    status = store.get("u1", rid)["analysis"]
    assert status["chat"]["state"] == "on" and status["chat"]["connection"]["messages"] == 15 and TOKEN not in repr(status)
    from test_live_triggers import captures
    assert any(c[0] == "chat" for c in captures(database))
    store.fenced(claim, "r", state="stopped")
    worker.tick()
    assert manager.sources == {} and transport.closed


def test_twitch_without_a_token_is_reported_unavailable_in_the_recording_status(world):
    store, database, tmp = world
    rid, _ = seed_twitch(store, database, {"auto": {"chat": {"enabled": True}}})
    AnalysisWorker(store, twitch=TwitchChatManager(store, credentials=lambda: None)).tick()
    chat = store.get("u1", rid)["analysis"]["chat"]
    assert chat["state"] == "unavailable" and "chat:read" in chat["detail"]
