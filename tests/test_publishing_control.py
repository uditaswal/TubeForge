"""Publishing control over the real service, executor and adapters with a fake YouTube and Instagram."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import logging
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from tubeforge import publishing_cli
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base, DestinationDeliveryRecord, SocialAccountRecord
from tubeforge.db.repositories import ArtifactRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.pipeline.delivery_executor import DeliveryExecutor
from tubeforge.pipeline.delivery_queue import DeliveryQueue
from tubeforge.pipeline.manual_publish import ManualPublishService
from tubeforge.pipeline.publishing_assets import PublishingAssetRegistry
from tubeforge.pipeline.publishing_control import PublishingControl
from tubeforge.providers.publishing.account_instagram import AccountInstagramAdapter
from tubeforge.providers.publishing.account_youtube import AccountYouTubeAdapter
from tubeforge.security.account_credentials import AccountCredentialManager
from tubeforge.security.auth import AuthService
from tubeforge.security.secrets import TokenCipher

ROOT = Path(__file__).resolve().parents[1]
SECRET = "very-secret-token"
FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"


class FakeYouTube:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.status = {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True, "embeddable": True}
        self.snippet: dict = {}
        self.stored_privacy: str | None = None  # force a different read-back
        self.lose_upload_reply = False
        self.thumbnail_status = 200
        self.captions: list[dict] = []
        self.accept_schedule = True
        self.playlists: list[dict] = []
        self.items: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        self.calls.append(f"{method} {path}")
        if path == "/youtube/v3/channels":
            return httpx.Response(200, json={"items": [{"id": "UC1"}]})
        if path == "/upload/youtube/v3/videos" and method == "POST":
            body = json.loads(request.content)
            self.snippet = {**body["snippet"], "channelId": "UC1"}
            self.status = {**self.status, **body["status"]}
            return httpx.Response(200, headers={"Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=1"})
        if path == "/upload/youtube/v3/videos":
            if self.lose_upload_reply:
                raise httpx.ReadError("reply lost")
            return httpx.Response(200, json={"id": "vid1"})
        if path == "/youtube/v3/videos" and method == "GET":
            status = dict(self.status)
            if self.stored_privacy:
                status["privacyStatus"] = self.stored_privacy
            return httpx.Response(200, json={"items": [{"id": "vid1", "snippet": self.snippet, "status": status, "processingDetails": {"processingStatus": "succeeded"}}]})
        if path == "/youtube/v3/videos" and method == "PUT":
            if self.accept_schedule:
                self.status = json.loads(request.content)["status"]
            return httpx.Response(200, json={})
        if path == "/upload/youtube/v3/thumbnails/set":
            return httpx.Response(self.thumbnail_status, json={"error": {"errors": [{"reason": "forbidden"}]}} if self.thumbnail_status != 200 else {})
        if path == "/youtube/v3/captions":
            return httpx.Response(200, json={"items": self.captions})
        if path == "/upload/youtube/v3/captions":
            self.captions.append({"snippet": {"language": "en", "trackKind": "standard"}})
            return httpx.Response(200, json={})
        if path == "/youtube/v3/playlists" and method == "GET":
            return httpx.Response(200, json={"items": self.playlists})
        if path == "/youtube/v3/playlists":
            body = json.loads(request.content)
            self.playlists.append({"id": "PL1", **body})
            return httpx.Response(200, json={"id": "PL1"})
        if path == "/youtube/v3/playlistItems" and method == "GET":
            return httpx.Response(200, json={"items": [{"id": "i"}] if request.url.params["playlistId"] in self.items else []})
        if path == "/youtube/v3/playlistItems":
            self.items.add(json.loads(request.content)["snippet"]["playlistId"])
            return httpx.Response(200, json={})
        raise AssertionError(f"unexpected call {method} {path}")

    def count(self, call: str) -> int:
        return self.calls.count(call)


def _png(width: int = 1280, height: int = 720) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + header + struct.pack(">I", zlib.crc32(b"IHDR" + header))


@pytest.fixture(scope="module")
def clip(tmp_path_factory) -> bytes:
    path = tmp_path_factory.mktemp("clip") / "short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=180x320:d=1:r=10", "-f", "lavfi", "-i", "anullsrc", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True, timeout=60)
    return path.read_bytes()


class World:
    def __init__(self, root: Path, clip: bytes) -> None:
        self.data = root / "data"
        (self.data / "out").mkdir(parents=True)
        self.video = self.data / "out" / "final.mp4"
        self.video.write_bytes(clip)
        self.thumbnail = self.data / "out" / "thumb.png"
        self.thumbnail.write_bytes(_png())
        self.srt = self.data / "out" / "final.srt"
        self.srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
        self.database = create_database(DatabaseConfig(url=f"sqlite:///{root / 'p.db'}"))
        Base.metadata.create_all(self.database.engine)
        sessions = self.database.session_factory
        cipher = TokenCipher(Fernet.generate_key().decode())
        now = datetime.now(UTC)
        with sessions.begin() as session:
            for account, platform, external, scopes in (("yt", "youtube", "UC1", [FORCE_SSL]), ("ig", "instagram", "1784", [])):
                session.add(SocialAccountRecord(id=account, platform=platform, display_name=account, external_account_id=external, auth_type="oauth",
                    credential_ciphertext=cipher.encrypt({"token": SECRET, "token_type": "instagram_long_lived"}), scopes_json=json.dumps(scopes),
                    token_expires_at=None, status="connected", capabilities_json='["upload_video"]', is_default=False, disabled=False,
                    last_validated_at=now, created_at=now, updated_at=now))
        artifacts = self.data / "artifacts"
        artifacts.mkdir()
        self.assets = PublishingAssetRegistry(sessions, JobRepository(sessions), ArtifactRepository(sessions), artifacts)
        self.youtube, self.instagram_calls = FakeYouTube(), []
        yt = AccountYouTubeAdapter(httpx.Client(transport=httpx.MockTransport(self.youtube)))

        def instagram(request: httpx.Request) -> httpx.Response:
            self.instagram_calls.append(str(request.url.path))
            return httpx.Response(500)

        queue = DeliveryQueue(sessions)
        manager = AccountCredentialManager(sessions, cipher, {})
        self.drafts = ManualPublishService(sessions)
        self.control = PublishingControl(sessions, drafts=self.drafts, assets=self.assets, queue=queue,
            adapters={"youtube": yt}, credentials=manager, data_root=self.data)
        self.executor = DeliveryExecutor(sessions, queue, cipher, self.assets.stage_root,
            {"youtube": yt, "instagram": AccountInstagramAdapter(httpx.Client(transport=httpx.MockTransport(instagram)))}, manager)
        self.control.set_defaults(made_for_kids=False, contains_synthetic_media=True)

    def prepare(self, **extra):
        options = dict(account_id="yt", video=self.video, title="A title", caption="A description", tags=["one"],
                       thumbnail=self.thumbnail, captions=self.srt)
        options.update(extra)
        return self.control.prepare(**options)

    def work(self) -> str:
        for _ in range(6):
            with self.database.session_factory.begin() as session:
                for row in session.scalars(select(DestinationDeliveryRecord)):
                    row.next_retry_at = None
            if self.executor.run_once("worker") is None:
                break
        return self.row().state

    def row(self):
        with self.database.session_factory() as session:
            return session.scalar(select(DestinationDeliveryRecord))

    def uploaded(self) -> str:
        post = self.prepare()["id"]
        self.control.upload_unlisted(post, actor="agent")
        assert self.work() == "published"
        return post

    def approve(self, post: str, platform: str = "youtube"):
        return self.control.approve(post, platform, digest=self.control.approval_request(post)["digest"], operator="operator")


@pytest.fixture
def world(tmp_path: Path, clip: bytes):
    value = World(tmp_path, clip)
    yield value
    value.database.dispose()


def _soon() -> datetime:
    return datetime.now(UTC) + timedelta(days=2)


def test_dry_runs_send_and_write_nothing(world: World) -> None:
    result = world.prepare(dry_run=True)
    assert result["dry_run"] and world.row() is None and not world.assets.stage_root.exists()
    post = world.prepare()["id"]
    assert world.control.upload_unlisted(post, actor="a", dry_run=True)["dry_run"]
    assert world.control.set_schedule(post, _soon(), dry_run=True)["dry_run"]
    assert world.control.cancel(post, actor="a", dry_run=True)["dry_run"]
    assert world.row().state == "draft" and world.youtube.calls == []


def test_unlisted_upload_is_read_back_then_gets_thumbnail_and_captions_once(world: World) -> None:
    post = world.uploaded()
    assert world.youtube.status["privacyStatus"] == "unlisted" and world.row().observed_visibility == "unlisted"
    world.control.apply_extras()
    world.control.apply_extras()
    assert world.control.status(post)[0]["extras"]["yt"] == {"thumbnail": "done", "captions": "done"}
    assert world.youtube.count("POST /upload/youtube/v3/thumbnails/set") == 1
    assert world.youtube.count("POST /upload/youtube/v3/captions") == 1


def test_playlist_is_added_once_and_a_public_one_never_exposes_an_unlisted_video(world: World) -> None:
    post = world.uploaded()
    assert world.control.add_to_playlist(post, "Mahabharat")["added"] is False
    assert world.control.add_to_playlist(post, "Mahabharat", create=True, dry_run=True)["would_create"]["privacy"] == "unlisted"
    assert world.control.add_to_playlist(post, "Mahabharat", create=True)["added"] is True
    assert world.control.add_to_playlist(post, "Mahabharat")["added"] is True
    assert world.youtube.count("POST /youtube/v3/playlistItems") == 1
    world.youtube.playlists = [{"id": "PL2", "snippet": {"title": "Mahabharat Katha"}, "status": {"privacyStatus": "public"}}]
    assert world.control.add_to_playlist(post, "Mahabharat")["added"] is False
    assert world.youtube.count("POST /youtube/v3/playlistItems") == 1


def test_cli_names_an_actor_without_a_passwd_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    from tubeforge import publishing_cli

    def missing() -> str:
        raise KeyError("getpwuid(): uid not found: 1000")

    monkeypatch.setattr(publishing_cli.getpass, "getuser", missing)
    assert publishing_cli._actor() == "container"


def test_thumbnail_failure_is_visible_and_does_not_fail_the_upload(world: World) -> None:
    post = world.uploaded()
    world.youtube.thumbnail_status = 400
    world.control.apply_extras()
    assert world.control.status(post)[0]["extras"]["yt"]["thumbnail"].startswith("failed")
    assert world.row().state == "published"


def test_read_back_that_is_not_unlisted_stops(world: World) -> None:
    world.youtube.stored_privacy = "private"
    post = world.prepare()["id"]
    world.control.upload_unlisted(post, actor="agent")
    assert world.work() != "published"
    assert "STOP" in world.row().error_message
    with pytest.raises(ValueError):
        world.approve(post)


def test_duplicate_retry_and_lost_reply_never_upload_twice(world: World) -> None:
    post = world.prepare()["id"]
    world.youtube.lose_upload_reply = True
    world.control.upload_unlisted(post, actor="agent")
    assert world.work() == "unknown_outcome"
    assert world.row().remote_session_id  # recorded before the bytes went
    world.work()
    with pytest.raises(ValueError):
        world.control.upload_unlisted(post, actor="agent")
    with pytest.raises(ValueError):
        world.prepare()  # same file, same account
    assert world.youtube.count("POST /upload/youtube/v3/videos") == 1


def test_approved_time_switches_to_private_with_publish_at_and_can_be_cancelled(world: World) -> None:
    post = world.uploaded()
    when = _soon()
    world.control.set_schedule(post, when)
    assert world.youtube.count("PUT /youtube/v3/videos") == 0
    world.approve(post)
    assert world.youtube.status["privacyStatus"] == "private" and world.youtube.status["publishAt"].endswith("Z")
    assert world.youtube.status["embeddable"] is True and world.youtube.status["containsSyntheticMedia"] is True
    world.control.cancel(post, actor="operator")
    assert world.youtube.status["privacyStatus"] == "unlisted" and "publishAt" not in world.youtube.status


def test_change_of_time_or_file_voids_the_approval(world: World) -> None:
    post = world.uploaded()
    stale = world.control.approval_request(post)["digest"]
    world.control.set_schedule(post, _soon())
    with pytest.raises(ValueError, match="changed"):
        world.control.approve(post, "youtube", digest=stale, operator="operator")
    staged = next(world.assets.stage_root.glob("*.mp4"))
    staged.write_bytes(staged.read_bytes() + b"x")
    with pytest.raises(ValueError, match="changed"):
        world.approve(post)
    assert world.youtube.count("PUT /youtube/v3/videos") == 0


def test_refused_schedule_change_is_reported(world: World) -> None:
    post = world.uploaded()
    world.control.set_schedule(post, _soon())
    world.youtube.accept_schedule = False
    with pytest.raises(ValueError, match="STOP"):
        world.approve(post)
    assert world.control.status(post)[0]["approval"]["applied_at"] is None


def test_instagram_is_never_called_without_approval(world: World) -> None:
    post = world.prepare(account_id="ig", title=None, tags=None, thumbnail=None, captions=None, caption="Reel caption")["id"]
    world.control.set_schedule(post, None)
    world.work()
    world.control.apply_extras()
    with pytest.raises(ValueError):
        world.control.upload_unlisted(post, actor="agent")
    assert world.instagram_calls == []
    world.approve(post, "instagram")
    world.work()
    assert world.instagram_calls  # only now


def test_cancelled_draft_frees_the_file(world: World) -> None:
    post = world.prepare()["id"]
    assert world.control.cancel(post, actor="operator")["state"] == "deleted"
    world.prepare()


def test_thumbnail_must_be_a_small_image(world: World) -> None:
    world.thumbnail.write_bytes(b"GIF89a")
    with pytest.raises(ValueError, match="JPEG or PNG"):
        world.prepare()
    world.thumbnail.write_bytes(_png() + bytes(2_000_000))
    with pytest.raises(ValueError, match="2 MB"):
        world.prepare()


def test_cli_approve_refuses_a_script_and_a_wrong_password(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    post = world.uploaded()
    auth = AuthService(world.database.session_factory)
    auth.create_admin("operator", "a-long-password-1")
    args = publishing_cli.parser().parse_args(["approve", post, "youtube"])
    with pytest.raises(ValueError, match="terminal"):
        publishing_cli.run(args, world.control, auth)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _: "operator")
    monkeypatch.setattr("getpass.getpass", lambda _: "wrong")
    with pytest.raises(ValueError, match="wrong username or password"):
        publishing_cli.run(args, world.control, auth)
    assert world.youtube.count("PUT /youtube/v3/videos") == 0


@pytest.mark.parametrize("command,blocked", [
    ("python3 scripts/publish_cli.py approve abc youtube", True),
    ("docker compose exec web python -m tubeforge.publishing_cli approve abc instagram", True),
    ("curl -X POST http://127.0.0.1:62065/api/publishing/control/abc/approve", True),
    ("python3 scripts/publish_cli.py approve abc youtube --dry-run", False),
    ("python3 scripts/publish_cli.py status", False),
])
def test_agent_hook_blocks_approve(command: str, blocked: bool) -> None:
    result = subprocess.run([sys.executable, str(ROOT / "scripts/hooks/approval_guard.py")], input=json.dumps({"tool_input": {"command": command}}),
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and ("deny" in result.stdout) is blocked


def test_no_secret_in_logs_or_status(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    post = world.uploaded()
    world.youtube.thumbnail_status = 401
    world.control.apply_extras()
    assert SECRET not in caplog.text and SECRET not in json.dumps(world.control.status(post))


# -- automatic release after 24 hours ----------------------------------------
def _clock(world: World) -> list:
    now = [datetime.now(UTC)]
    world.control.clock = lambda: now[0]
    return now


def _auto(world: World) -> str:
    world.control.set_release_mode("auto_after_24h", actor="operator")
    post = world.uploaded()
    world.control.auto_release_tick()  # verified: the 24-hour window starts
    return post


def test_password_mode_never_releases_by_itself(world: World) -> None:
    now = _clock(world)
    world.uploaded()
    now[0] += timedelta(days=3)
    assert world.control.auto_release_tick() == [] and world.youtube.count("PUT /youtube/v3/videos") == 0


def test_auto_release_waits_24_hours_and_leaves_earlier_uploads_alone(world: World) -> None:
    now = _clock(world)
    post = _auto(world)
    now[0] += timedelta(hours=23)
    world.control.auto_release_tick()
    assert world.youtube.status["privacyStatus"] == "unlisted"
    now[0] += timedelta(hours=2)
    world.control.auto_release_tick()
    world.control.auto_release_tick()
    assert world.youtube.status["privacyStatus"] == "public" and world.youtube.count("PUT /youtube/v3/videos") == 1
    assert world.row().observed_visibility == "public"
    assert world.control.status(post)[0]["approval"]["actor"] == "auto after 24 hours"


def test_an_upload_made_before_auto_release_was_on_stays_unlisted(world: World) -> None:
    now = _clock(world)
    world.uploaded()
    world.control.set_release_mode("auto_after_24h", actor="operator")
    world.control.auto_release_tick()
    now[0] += timedelta(days=3)
    assert world.control.auto_release_tick() == [] and world.youtube.count("PUT /youtube/v3/videos") == 0


@pytest.mark.parametrize("stop", ["keep", "switch_off", "set_time"])
def test_the_operator_can_stop_a_pending_auto_release(world: World, stop: str) -> None:
    now = _clock(world)
    post = _auto(world)
    if stop == "keep":
        world.control.cancel(post, actor="operator")
    elif stop == "set_time":
        world.control.set_schedule(post, _soon())
    else:
        world.control.set_release_mode("password", actor="operator")
        now[0] += timedelta(seconds=1)
        world.control.set_release_mode("auto_after_24h", actor="operator")
    now[0] += timedelta(days=3)
    world.control.auto_release_tick()
    assert world.youtube.status["privacyStatus"] == "unlisted" and world.youtube.count("PUT /youtube/v3/videos") == 0


def test_a_video_changed_to_private_in_youtube_is_left_alone(world: World) -> None:
    now = _clock(world)
    post = _auto(world)
    world.youtube.status["privacyStatus"] = "private"
    now[0] += timedelta(days=2)
    world.control.auto_release_tick()
    assert world.youtube.count("PUT /youtube/v3/videos") == 0
    assert "private" in world.control.status(post)[0]["auto_release"]["stopped"]


def test_a_refused_auto_release_is_retried_hourly_then_given_up(world: World) -> None:
    now = _clock(world)
    post = _auto(world)
    world.youtube.accept_schedule = False
    now[0] += timedelta(days=2)
    for _ in range(5):
        world.control.auto_release_tick()
        world.control.auto_release_tick()
        now[0] += timedelta(hours=2)
    assert world.youtube.count("PUT /youtube/v3/videos") == 3
    assert world.control.status(post)[0]["auto_release"]["stopped"].startswith("left unlisted")
