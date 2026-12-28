"""One service for the CLI and the dashboard: prepare, upload unlisted, schedule, approve, cancel.

Built on the existing draft, queue and adapters; it sends nothing that the publisher worker could send.
Release approval is bound to the exact file hash, account, remote video, metadata and time.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
import logging
import os
from pathlib import Path
import struct

from sqlalchemy import delete, select, text

from tubeforge.db.models import DestinationDeliveryRecord, PublishJobRecord, PublishingAssetRecord, SocialAccountRecord
from tubeforge.pipeline import release_mode

LOG = logging.getLogger(__name__)
THUMBNAIL_LIMIT = 2_000_000
DEFAULT_KEYS = ("made_for_kids", "contains_synthetic_media")


class PublishingControl:
    def __init__(self, sessions, *, drafts, assets, queue, adapters=None, credentials=None, data_root: Path, clock=None) -> None:
        self.sessions, self.drafts, self.assets, self.queue = sessions, drafts, assets, queue
        self.adapters, self.credentials = adapters or {}, credentials
        self.data_root = Path(data_root)
        self.clock = clock or (lambda: datetime.now(UTC))

    # -- operator defaults ------------------------------------------------
    @property
    def _defaults_path(self) -> Path:
        return self.data_root / "publishing" / "defaults.json"

    def defaults(self) -> dict[str, bool | None]:
        try:
            stored = json.loads(self._defaults_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            stored = {}
        return {key: stored.get(key) if type(stored.get(key)) is bool else None for key in DEFAULT_KEYS}

    def set_defaults(self, *, made_for_kids: bool, contains_synthetic_media: bool) -> dict[str, bool]:
        value = {"made_for_kids": made_for_kids, "contains_synthetic_media": contains_synthetic_media}
        if any(type(item) is not bool for item in value.values()):
            raise ValueError("both values must be yes or no")
        self._defaults_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._defaults_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value) + "\n", encoding="utf-8")
        os.replace(temporary, self._defaults_path)
        return value

    def release_mode(self) -> dict[str, str | None]:
        return release_mode.read(self.data_root)

    def set_release_mode(self, mode: str, *, actor: str) -> dict[str, str | None]:
        """Operator only. Callers must have checked the operator's password before turning automatic release on."""
        return release_mode.write(self.data_root, mode, actor=actor, now=self.clock())

    # -- reading ------------------------------------------------------------
    def status(self, post_id: str | None = None, *, limit: int = 30) -> list[dict]:
        with self.sessions() as session:
            query = select(PublishJobRecord).order_by(PublishJobRecord.created_at.desc()).limit(limit)
            if post_id:
                query = select(PublishJobRecord).where(PublishJobRecord.id == post_id)
            result = []
            for post in session.scalars(query):
                asset = session.get(PublishingAssetRecord, post.asset_id)
                data = json.loads(post.metadata_json)
                rows = session.scalars(select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.publish_job_id == post.id))
                result.append({
                    "id": post.id, "state": post.state, "file_sha256": asset.sha256 if asset else None,
                    "release": data.get("release"), "approval": data.get("release_approval"),
                    "auto_release": self._live_marker(data),
                    "extras": data.get("extras", {}), "quizzes_entered": bool(data.get("quizzes_entered")),
                    "destinations": [{
                        "delivery_id": row.id, "platform": row.platform, "account_id": row.account_id, "state": row.state,
                        "visibility": row.observed_visibility, "url": row.remote_url, "error": row.error_message,
                        "metadata": {k: v for k, v in json.loads(row.metadata_json).items() if k != "disclosure_review"},
                    } for row in rows],
                })
        if post_id and not result:
            raise KeyError(post_id)
        return result

    def accounts(self) -> list[dict]:
        with self.sessions() as session:
            return [{"id": a.id, "platform": a.platform, "name": a.display_name, "status": a.status}
                    for a in session.scalars(select(SocialAccountRecord).where(SocialAccountRecord.disabled.is_(False)))]

    # -- prepare ------------------------------------------------------------
    def prepare(self, *, account_id: str, caption: str, video: Path | None = None, job_id: str | None = None,
                title: str | None = None, tags: list[str] | None = None, hashtags: list[str] | None = None,
                thumbnail: Path | None = None, captions: Path | None = None, language: str = "en",
                video_format: str = "short", made_for_kids: bool | None = None,
                contains_synthetic_media: bool | None = None, dry_run: bool = False) -> dict:
        """Create one local draft for one destination. Nothing is sent."""
        if (video is None) == (job_id is None):
            raise ValueError("give either a video file or a job id")
        with self.sessions() as session:
            account = session.get(SocialAccountRecord, account_id)
            if account is None:
                raise ValueError("unknown account")
            platform = account.platform
        values = self.defaults()
        values.update({key: value for key, value in (("made_for_kids", made_for_kids), ("contains_synthetic_media", contains_synthetic_media)) if value is not None})
        notes = []
        if platform == "youtube":
            if any(values[key] is None for key in DEFAULT_KEYS):
                raise ValueError("set made-for-kids and AI-disclosure values first (publish_cli.py defaults)")
            metadata = {"title": title, "caption": caption, "tags": tags or [], "visibility": "unlisted", "video_format": video_format}
            if thumbnail is not None:
                content, width, height = _read_thumbnail(thumbnail)
                if (width, height) != (1280, 720):
                    notes.append(f"thumbnail is {width}x{height}, not 1280x720")
                metadata["thumbnail_sha256"] = hashlib.sha256(content).hexdigest()
            if captions is not None:
                metadata["srt_sha256"] = hashlib.sha256(captions.read_bytes()).hexdigest()
                metadata["srt_language"] = language
        else:
            metadata = {"caption": caption, "hashtags": hashtags or []}
        self.drafts._validate_metadata(platform, metadata)
        if video is not None and (not video.is_file() or video.suffix.lower() != ".mp4"):
            raise ValueError("video must be an .mp4 file")
        if dry_run:
            return {"dry_run": True, "sends": "nothing", "platform": platform, "file_sha256": _sha256(video) if video else None,
                    "job_id": job_id, "metadata": metadata, "youtube_values": values if platform == "youtube" else None, "notes": notes}
        asset = self.assets.register_file(video) if video is not None else self.assets.register_final(job_id)
        if video is not None:
            # Import the immutable staged bytes, so the review player matches the draft.
            from types import SimpleNamespace
            from tubeforge.reference.manual_import import Entry, import_entries, sha256_file
            runtime = SimpleNamespace(database=SimpleNamespace(session_factory=self.sessions),
                                      jobs=self.assets.jobs, artifacts=self.assets.artifacts)
            if sha256_file(Path(asset.staged_path)) != asset.sha256:
                raise ValueError("staged video changed; prepare the draft again")
            entry = Entry(Path(asset.staged_path), (title or video.stem)[:500], description=caption, extra={"expected_sha256": asset.sha256})
            tracked = import_entries(runtime, [entry], self.assets.artifact_root)[0]
            if tracked.status not in ("imported", "already tracked"):
                raise ValueError(f"could not add video to Generations: {tracked.detail}")
        if thumbnail is not None and platform == "youtube":
            self._stage_thumbnail(thumbnail, metadata["thumbnail_sha256"])
        if captions is not None and platform == "youtube":
            self.assets.stage_captions(captions)
        post = self.drafts.create_draft(asset.id, {account_id: metadata},
            standing_unlisted=values if platform == "youtube" else None)
        return {"id": post.id, "platform": platform, "file_sha256": asset.sha256, "state": "draft", "notes": notes}

    def _stage_thumbnail(self, source: Path, digest: str) -> None:
        content, _, _ = _read_thumbnail(source)
        directory = self.assets.stage_root / "thumbnails"
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{digest}.{'png' if content.startswith(bytes([0x89])) else 'jpg'}"
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(content)
        os.replace(temporary, target)

    # -- upload unlisted (standing approval) ----------------------------------
    def upload_unlisted(self, post_id: str, *, actor: str, dry_run: bool = False) -> dict:
        post, asset, row = self._load(post_id)
        metadata = json.loads(row.metadata_json)
        if row.platform != "youtube" or metadata.get("visibility") != "unlisted":
            raise ValueError("only an unlisted YouTube draft can be uploaded without approval")
        self.assets.preview_path(asset.id)  # rehash: the staged file must be the reviewed one
        if dry_run:
            return {"dry_run": True, "sends": "videos.insert (unlisted), then thumbnail and captions after it is verified",
                    "file_sha256": asset.sha256, "metadata": {k: v for k, v in metadata.items() if k != "disclosure_review"}}
        self.drafts.submit(post_id, reviewed_identity=self.drafts.review_identity(post_id), actor=actor[:64], supported_platforms={"youtube"})
        mode = self.release_mode()
        if mode["mode"] == release_mode.AUTO:
            self._update(post_id, auto_release={"since": mode["since"], "due_at": None})
            return {"id": post_id, "state": "queued", "auto_release": True,
                    "note": "the publisher worker uploads it unlisted; it goes public 24 hours after YouTube confirms it unless you keep it unlisted"}
        return {"id": post_id, "state": "queued", "note": "the publisher worker uploads it and reads it back"}

    # -- automatic release (only while the operator has it switched on) -----------
    def _live_marker(self, data: dict) -> dict | None:
        """The post's automatic-release record, if it still belongs to the current choice."""
        marker, mode = data.get("auto_release"), self.release_mode()
        if not marker or mode["mode"] != release_mode.AUTO or marker.get("since") != mode["since"]:
            return None
        return marker

    def auto_release_tick(self) -> list[dict]:
        """Start the 24-hour window of verified unlisted uploads and publish those whose window has passed."""
        if self.release_mode()["mode"] != release_mode.AUTO:
            return []
        with self.sessions() as session:
            rows = list(session.scalars(select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.platform == "youtube",
                DestinationDeliveryRecord.state == "published", DestinationDeliveryRecord.remote_id.is_not(None),
                DestinationDeliveryRecord.observed_visibility == "unlisted")))
        results = []
        for row in rows:
            marker = self._marker_of(row.publish_job_id)
            if marker is None or marker.get("stopped"):
                continue
            now = self.clock()
            if marker.get("due_at") is None:
                due = (now + release_mode.REVIEW_WINDOW).isoformat()
                self._update(row.publish_job_id, auto_release={**marker, "due_at": due})
                results.append({"id": row.publish_job_id, "due_at": due})
                continue
            if now < datetime.fromisoformat(marker["due_at"]) or (marker.get("retry_at") and now < datetime.fromisoformat(marker["retry_at"])):
                continue
            results.append(self._release_now(row, marker))
        return results

    def _marker_of(self, post_id: str) -> dict | None:
        with self.sessions() as session:
            data = json.loads(session.get(PublishJobRecord, post_id).metadata_json)
        if data.get("release") or (data.get("release_approval") or {}).get("applied_at"):
            return None  # the operator chose a time or already released it
        return self._live_marker(data)

    def _release_now(self, row, marker: dict) -> dict:
        post_id = row.publish_job_id
        try:
            adapter, credential = self._youtube(row.account_id)
            current = adapter.read_status(remote_id=row.remote_id, credential=credential).get("privacyStatus")
            if current != "unlisted":
                reason = f"left alone: it is {current} on YouTube"
                self._update(post_id, auto_release={**marker, "stopped": reason})
                return {"id": post_id, "stopped": reason}
            if self._marker_of(post_id) is None:  # held or switched off while we were asking YouTube
                return {"id": post_id, "stopped": "held"}
            adapter.update_status(remote_id=row.remote_id, credential=credential, privacy="public", publish_at=None)
            if adapter.read_status(remote_id=row.remote_id, credential=credential).get("privacyStatus") != "public":
                raise ValueError("YouTube did not accept the change to public")
        except Exception as error:  # recorded and shown; tried again, then left unlisted
            reason = str(error)[:200] if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__
            attempts = marker.get("attempts", 0) + 1
            changes = {**marker, "attempts": attempts, "error": reason,
                       "retry_at": (self.clock() + timedelta(hours=1)).isoformat()}
            if attempts >= 3:
                changes["stopped"] = f"left unlisted after {attempts} tries: {reason}"
            self._update(post_id, auto_release=changes)
            LOG.warning("automatic release failed for post %s: %s", post_id, type(error).__name__)
            return {"id": post_id, "error": reason}
        stamp = self.clock().isoformat()
        self._update(post_id, auto_release={**marker, "released_at": stamp, "stopped": "released"},
                     release_approval={"actor": "auto after 24 hours", "at": stamp, "applied_at": stamp})
        self._observe(row.id, "public")
        LOG.info("automatic release made post %s public", post_id)
        return {"id": post_id, "privacy": "public"}

    # -- release ------------------------------------------------------------
    def set_schedule(self, post_id: str, publish_at: datetime | None, *, dry_run: bool = False) -> dict:
        """Propose a release time (None = as soon as approved). Any earlier approval is dropped."""
        self._load(post_id)
        stamp = self._future(publish_at)
        if dry_run:
            return {"dry_run": True, "sends": "nothing", "publish_at": stamp}
        with self.sessions() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            post = session.get(PublishJobRecord, post_id)
            data = json.loads(post.metadata_json)
            if (data.get("release_approval") or {}).get("applied_at"):
                raise ValueError("already released; cancel first")
            data["release"] = {"publish_at": stamp}
            data.pop("release_approval", None)
            data.pop("auto_release", None)
            post.metadata_json = json.dumps(data, sort_keys=True)
            session.commit()
        return {"id": post_id, "publish_at": stamp, "approval": "required"}

    def approval_request(self, post_id: str) -> dict:
        """Exactly what an approval would cover, with its digest."""
        post, asset, row = self._load(post_id)
        release = json.loads(post.metadata_json).get("release") or {"publish_at": None}
        metadata = json.loads(row.metadata_json)
        subject = {"platform": row.platform, "account_id": row.account_id, "external_account_id": row.external_account_id,
                   "file_sha256": asset.sha256, "remote_id": row.remote_id if row.platform == "youtube" else None,
                   "metadata": metadata, "publish_at": release["publish_at"]}
        digest = hashlib.sha256(json.dumps(subject, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return {**subject, "metadata": {k: v for k, v in metadata.items() if k != "disclosure_review"}, "digest": digest}

    def approve(self, post_id: str, platform: str, *, digest: str, operator: str, dry_run: bool = False,
                supported_platforms: set[str] | None = None) -> dict:
        """Operator only. Callers must have checked the operator's password (CLI and API do)."""
        post, asset, row = self._load(post_id)
        if row.platform != platform:
            raise ValueError(f"this draft is for {row.platform}")
        request = self.approval_request(post_id)
        if digest != request["digest"]:
            raise ValueError("the video or its details changed; review and approve again")
        self.assets.preview_path(asset.id)  # changed or missing file voids approval
        publish_at = request["publish_at"]
        if publish_at is not None:
            self._future(datetime.fromisoformat(publish_at))
        if platform == "youtube":
            if row.state != "published" or row.observed_visibility != "unlisted" and not _approved_before(post, digest):
                raise ValueError("upload it unlisted and wait for the read-back before approving a release")
        elif row.state != "draft":
            raise ValueError("this Instagram draft was already submitted")
        if dry_run:
            what = ("videos.update: privacyStatus=private with publishAt" if publish_at else "videos.update: privacyStatus=public") if platform == "youtube" else "create a Reel container, upload, then publish"
            return {"dry_run": True, "sends": what, "approval": request}
        approval = {"digest": digest, "actor": operator, "at": self.clock().isoformat(), "applied_at": None}
        self._update(post_id, release_approval=approval)
        if platform == "instagram":
            self.drafts.submit(post_id, reviewed_identity=self.drafts.review_identity(post_id), actor=operator[:64],
                supported_platforms=supported_platforms or {"instagram"}, confirmed_public_accounts=frozenset({row.account_id}),
                scheduled_for=datetime.fromisoformat(publish_at) if publish_at else None, cadence_override=True)
            self._update(post_id, release_approval={**approval, "applied_at": self.clock().isoformat()})
            return {"id": post_id, "state": "queued", "publish_at": publish_at}
        privacy = "private" if publish_at else "public"
        adapter, credential = self._youtube(row.account_id)
        adapter.update_status(remote_id=row.remote_id, credential=credential, privacy=privacy, publish_at=_utc_z(publish_at))
        observed = adapter.read_status(remote_id=row.remote_id, credential=credential)
        if observed.get("privacyStatus") != privacy or (publish_at and not _same_time(observed.get("publishAt"), publish_at)):
            raise ValueError(f"STOP: YouTube did not accept the change (privacy={observed.get('privacyStatus')}, publishAt={observed.get('publishAt')})")
        self._update(post_id, release_approval={**approval, "applied_at": self.clock().isoformat()})
        self._observe(row.id, privacy)
        return {"id": post_id, "privacy": privacy, "publish_at": publish_at, "url": row.remote_url}

    def cancel(self, post_id: str, *, actor: str, dry_run: bool = False) -> dict:
        post, _, row = self._load(post_id)
        approval = json.loads(post.metadata_json).get("release_approval") or {}
        if row.state == "draft":
            if dry_run:
                return {"dry_run": True, "sends": "nothing", "would": "delete the local draft"}
            with self.sessions() as session:
                session.execute(text("BEGIN IMMEDIATE"))
                session.execute(delete(DestinationDeliveryRecord).where(DestinationDeliveryRecord.publish_job_id == post_id, DestinationDeliveryRecord.state == "draft"))
                session.execute(delete(PublishJobRecord).where(PublishJobRecord.id == post_id, PublishJobRecord.state == "draft"))
                session.commit()
            return {"id": post_id, "state": "deleted"}
        if row.platform == "youtube" and row.state == "published":
            publish_at = (json.loads(post.metadata_json).get("release") or {}).get("publish_at")
            if not approval.get("applied_at"):
                if not dry_run:
                    self._update(post_id, release=None, release_approval=None, auto_release=None)
                return {"id": post_id, "sends": "nothing", "state": "release proposal withdrawn; video stays unlisted"}
            if not publish_at or datetime.fromisoformat(publish_at) <= self.clock():
                raise ValueError("the video is already public; change it in YouTube Studio")
            if dry_run:
                return {"dry_run": True, "sends": "videos.update: privacyStatus=unlisted, no publishAt"}
            adapter, credential = self._youtube(row.account_id)
            adapter.update_status(remote_id=row.remote_id, credential=credential, privacy="unlisted", publish_at=None)
            if adapter.read_status(remote_id=row.remote_id, credential=credential).get("privacyStatus") != "unlisted":
                raise ValueError("STOP: YouTube did not confirm the video is unlisted again")
            self._update(post_id, release=None, release_approval=None)
            self._observe(row.id, "unlisted")
            return {"id": post_id, "state": "schedule cancelled; video is unlisted"}
        if dry_run:
            return {"dry_run": True, "sends": "nothing", "would": "cancel the queued delivery"}
        return {"id": post_id, "state": self.queue.pending_action(row.id, "cancel", actor[:64])}

    def quizzes_entered(self, post_id: str, value: bool) -> dict:
        self._update(post_id, quizzes_entered=bool(value))
        return {"id": post_id, "quizzes_entered": bool(value)}

    # -- playlist -------------------------------------------------------------
    def add_to_playlist(self, post_id: str, name: str, *, create: bool = False, dry_run: bool = False) -> dict:
        """Put a verified upload into the channel's playlist of this name. A missing one is created unlisted."""
        _, _, row = self._load(post_id)
        if row.platform != "youtube" or row.state != "published" or not row.remote_id:
            raise ValueError("upload the video and wait for its verification first")
        adapter, credential = self._youtube(row.account_id)
        playlists = adapter.own_playlists(credential=credential)
        matches = [item for item in playlists if name.casefold() in item["title"].casefold()]
        exact = [item for item in matches if item["title"].casefold() == name.casefold()]
        matches = exact or matches
        if len(matches) > 1:
            raise ValueError("more than one playlist matches: " + ", ".join(item["title"] for item in matches))
        if not matches:
            if not create:
                return {"id": post_id, "added": False, "note": "no playlist matches", "playlists": [item["title"] for item in playlists]}
            if dry_run:
                return {"dry_run": True, "sends": "nothing", "would_create": {"title": name, "privacy": "unlisted"}}
            matches = [{"id": adapter.create_playlist(credential=credential, title=name, privacy="unlisted"), "title": name, "privacy": "unlisted"}]
        playlist = matches[0]
        # A public playlist would show an unlisted video to anyone, which is a release without approval.
        if playlist["privacy"] == "public" and row.observed_visibility != "public":
            return {"id": post_id, "added": False, "playlist": playlist["title"], "privacy": "public",
                    "note": "the playlist is public and the video is not: add it after you approve the release"}
        if dry_run:
            return {"dry_run": True, "sends": "nothing", "would_add_to": playlist["title"], "privacy": playlist["privacy"]}
        if not adapter.in_playlist(credential=credential, playlist_id=playlist["id"], remote_id=row.remote_id):
            adapter.add_to_playlist(credential=credential, playlist_id=playlist["id"], remote_id=row.remote_id)
        return {"id": post_id, "added": True, "playlist": playlist["title"], "privacy": playlist["privacy"]}

    # -- thumbnail and captions, once the upload is verified -------------------
    def apply_extras(self, post_id: str | None = None, *, retry_failed: bool = False, dry_run: bool = False) -> list[dict]:
        with self.sessions() as session:
            query = select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.platform == "youtube",
                DestinationDeliveryRecord.state == "published", DestinationDeliveryRecord.remote_id.is_not(None))
            if post_id:
                query = query.where(DestinationDeliveryRecord.publish_job_id == post_id)
            rows = list(session.scalars(query))
            done = {row.publish_job_id: json.loads(session.get(PublishJobRecord, row.publish_job_id).metadata_json).get("extras", {}) for row in rows}
        results = []
        for row in rows:
            metadata = json.loads(row.metadata_json)
            state = dict(done[row.publish_job_id].get(row.account_id, {}))
            wanted = [name for name, key in (("thumbnail", "thumbnail_sha256"), ("captions", "srt_sha256"))
                      if metadata.get(key) and state.get(name) != "done" and (retry_failed or name not in state)]
            if not wanted:
                continue
            if dry_run:
                results.append({"id": row.publish_job_id, "would_send": wanted})
                continue
            for name in wanted:
                try:
                    adapter, credential = self._youtube(row.account_id)
                    if name == "thumbnail":
                        adapter.set_thumbnail(remote_id=row.remote_id, credential=credential, content=self._staged("thumbnails", metadata["thumbnail_sha256"]))
                    elif not adapter.has_captions(remote_id=row.remote_id, credential=credential, language=metadata["srt_language"]):
                        adapter.insert_captions(remote_id=row.remote_id, credential=credential, language=metadata["srt_language"], content=self._staged("captions", metadata["srt_sha256"]))
                    state[name] = "done"
                except Exception as error:  # recorded and shown; never changes the upload's outcome
                    reason = str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__
                    state[name] = f"failed: {reason[:200]}"
                    LOG.warning("publishing %s failed for post %s: %s", name, row.publish_job_id, type(error).__name__)
                with self.sessions() as session:
                    session.execute(text("BEGIN IMMEDIATE"))
                    post = session.get(PublishJobRecord, row.publish_job_id)
                    data = json.loads(post.metadata_json)
                    data.setdefault("extras", {})[row.account_id] = state
                    post.metadata_json = json.dumps(data, sort_keys=True)
                    session.commit()
            results.append({"id": row.publish_job_id, **state})
        return results

    # -- internals -------------------------------------------------------------
    def _load(self, post_id: str):
        with self.sessions() as session:
            post = session.get(PublishJobRecord, post_id)
            if post is None:
                raise KeyError(post_id)
            asset = session.get(PublishingAssetRecord, post.asset_id)
            rows = list(session.scalars(select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.publish_job_id == post_id)))
        if asset is None or len(rows) != 1:
            raise ValueError("this command handles one destination per post")
        return post, asset, rows[0]

    def _update(self, post_id: str, **changes) -> None:
        with self.sessions() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            post = session.get(PublishJobRecord, post_id)
            data = json.loads(post.metadata_json)
            for key, value in changes.items():
                if value is None:
                    data.pop(key, None)
                else:
                    data[key] = value
            post.metadata_json = json.dumps(data, sort_keys=True)
            session.commit()

    def _observe(self, delivery_id: str, visibility: str) -> None:
        with self.sessions() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            session.get(DestinationDeliveryRecord, delivery_id).observed_visibility = visibility
            session.commit()

    def _youtube(self, account_id: str):
        adapter = self.adapters.get("youtube")
        if adapter is None or self.credentials is None:
            raise ValueError("YouTube is not configured here")
        with self.sessions() as session:
            account = session.get(SocialAccountRecord, account_id)
            if "https://www.googleapis.com/auth/youtube.force-ssl" not in json.loads(account.scopes_json or "[]"):
                raise ValueError("reconnect the YouTube channel to grant youtube.force-ssl")
        return adapter, self.credentials.resolve(account_id, "publishing-control")

    def _staged(self, kind: str, digest: str) -> bytes:
        directory = self.assets.stage_root / kind
        for suffix in (("jpg", "png") if kind == "thumbnails" else ("srt",)):
            path = directory / f"{digest}.{suffix}"
            if path.is_file() and not path.is_symlink():
                content = path.read_bytes()
                if hashlib.sha256(content).hexdigest() == digest:
                    return content
        raise ValueError(f"staged {kind} file is missing or changed")

    def _future(self, stamp: datetime | None) -> str | None:
        if stamp is None:
            return None
        if stamp.utcoffset() is None or stamp <= self.clock() + timedelta(minutes=1):
            raise ValueError("release time needs a time zone and must be in the future")
        return stamp.astimezone(UTC).isoformat()


def _approved_before(post, digest: str) -> bool:
    """A lost reply leaves the approval recorded but not applied; approving again may finish it."""
    approval = json.loads(post.metadata_json).get("release_approval") or {}
    return approval.get("digest") == digest and not approval.get("applied_at")


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _utc_z(value: str | None) -> str | None:
    return value.replace("+00:00", "Z") if value else None


def _same_time(observed: object, expected: str) -> bool:
    try:
        return datetime.fromisoformat(str(observed).replace("Z", "+00:00")) == datetime.fromisoformat(expected)
    except ValueError:
        return False


def _read_thumbnail(path: Path) -> tuple[bytes, int, int]:
    """JPEG or PNG under 2 MB, with its size read from the header."""
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size < THUMBNAIL_LIMIT:
        raise ValueError("thumbnail must be a file under 2 MB")
    content = path.read_bytes()
    if content.startswith(b"\x89PNG\r\n\x1a\n") and len(content) > 24:
        width, height = struct.unpack(">II", content[16:24])
        return content, width, height
    if content.startswith(b"\xff\xd8"):
        offset = 2
        while offset + 9 < len(content) and content[offset] == 0xFF:
            marker, length = content[offset + 1], int.from_bytes(content[offset + 2:offset + 4], "big")
            if 0xC0 <= marker <= 0xCF and marker not in {0xC4, 0xC8, 0xCC}:
                height, width = struct.unpack(">HH", content[offset + 5:offset + 9])
                return content, width, height
            offset += 2 + length
    raise ValueError("thumbnail must be a JPEG or PNG image")


def build_control(settings, database) -> PublishingControl:
    """Wire the service the way the publisher worker does, from settings and the environment."""
    from tubeforge.db.batch_review import BatchReviewRepository
    from tubeforge.db.repositories import ArtifactRepository, JobRepository
    from tubeforge.pipeline.delivery_queue import DeliveryQueue
    from tubeforge.pipeline.manual_publish import ManualPublishService
    from tubeforge.pipeline.music import MusicCatalog
    from tubeforge.pipeline.publishing_assets import PublishingAssetRegistry
    from tubeforge.providers.publishing.account_youtube import AccountYouTubeAdapter
    from tubeforge.security.account_credentials import AccountCredentialManager, GoogleCredentialRefresher
    from tubeforge.security.secrets import TokenCipher

    voice = settings.pipeline.voice
    ffprobe = str(voice.ffprobe_executable)
    music = MusicCatalog(voice.artifact_root.parent / "music", settings.pipeline.video_generation.music_catalog, ffprobe=ffprobe)
    reviews = BatchReviewRepository(database.session_factory, voice.artifact_root, music)
    assets = PublishingAssetRegistry(database.session_factory, JobRepository(database.session_factory),
        ArtifactRepository(database.session_factory), voice.artifact_root, ffprobe=ffprobe, max_bytes=settings.pipeline.youtube.max_upload_bytes)
    credentials = None
    key = os.environ.get("TUBEFORGE_ACCOUNT_ENCRYPTION_KEY")
    if key:
        credentials = AccountCredentialManager(database.session_factory, TokenCipher(key), {"youtube": GoogleCredentialRefresher()})
    return PublishingControl(database.session_factory, drafts=ManualPublishService(database.session_factory, review_repository=reviews),
        assets=assets, queue=DeliveryQueue(database.session_factory), credentials=credentials,
        adapters={"youtube": AccountYouTubeAdapter(ffprobe=ffprobe)}, data_root=voice.artifact_root.parent)
