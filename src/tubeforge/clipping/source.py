"""Source URL validation and metadata inspection. No web server ever fetches a URL directly."""

from __future__ import annotations

import ipaddress
import json
import shutil
import subprocess
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from tubeforge.core.errors import ProviderValidationError, RetryableProviderError


class SourceProvider(Protocol):
    """Provider boundary for future YouTube, Kick, Twitch, and direct media."""

    def can_handle(self, url: str) -> bool: ...
    def inspect(self, url: str) -> dict[str, object]: ...


def validate_source_url(value: str) -> str:
    """Allow public HTTP(S) media URLs while rejecting local-network targets."""
    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ProviderValidationError("source URL must be a public HTTP(S) URL without credentials")
    host = parsed.hostname.rstrip(".").casefold()
    if host == "localhost" or host.endswith(".localhost"):
        raise ProviderValidationError("local source URLs are not allowed")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return parsed.geturl()
    if not address.is_global:
        raise ProviderValidationError("private or reserved source IP addresses are not allowed")
    return parsed.geturl()


def youtube_extractor_arguments(cookies_file: Path | None = None) -> list[str]:
    """Shared YouTube player-challenge support for file and live extraction."""
    arguments: list[str] = []
    if not shutil.which("deno") and shutil.which("node"):
        arguments += ["--js-runtimes", "node", "--remote-components", "ejs:github"]
    if cookies_file is not None and cookies_file.is_file():
        arguments += ["--cookies", str(cookies_file)]
    return arguments


class YtDlpSourceProvider:
    """A subprocess adapter so acquisition is auditable and easy to mock."""

    def __init__(self, executable: str = "yt-dlp", timeout_seconds: int = 900, cookies_file: Path | str | None = None) -> None:
        self.executable, self.timeout_seconds = executable, timeout_seconds
        self.cookies_file = Path(cookies_file) if cookies_file else None

    def _extra_arguments(self) -> list[str]:
        """A JavaScript runtime for YouTube's player challenge, and the operator's cookies when they exist."""
        return youtube_extractor_arguments(self.cookies_file)

    def can_handle(self, url: str) -> bool:
        try:
            validate_source_url(url)
        except ProviderValidationError:
            return False
        return True

    def inspect(self, url: str) -> dict[str, object]:
        from tubeforge.clipping.stored_upload import parse_stored_upload_url
        upload_id = parse_stored_upload_url(url)
        if upload_id is not None:  # an operator upload on the data volume: no network, nothing for yt-dlp to do
            return _stored_upload_metadata(url, upload_id)
        safe_url = validate_source_url(url)
        try:
            completed = subprocess.run(
                [self.executable, "--dump-single-json", "--no-playlist", "--no-warnings", "--socket-timeout", str(self.timeout_seconds), "--retries", "0", *self._extra_arguments(), safe_url],
                text=True, capture_output=True, timeout=self.timeout_seconds, check=False,
            )
        except FileNotFoundError as error:
            raise ProviderValidationError("yt-dlp is not installed in the TubeForge worker image") from error
        except subprocess.TimeoutExpired as error:
            raise RetryableProviderError("source inspection timed out") from error
        if completed.returncode:
            if "sign in to confirm" in completed.stderr.replace("\u2019", "'").lower():
                have = self.cookies_file is not None and self.cookies_file.is_file()
                raise ProviderValidationError(("YouTube still asked to confirm this is not a bot even with your cookies: they may have expired; export them again. " if have else "YouTube asked to confirm this is not a bot. Export your YouTube cookies from a logged-in browser as a Netscape cookies.txt file, save it as data/config/youtube-cookies.txt, and retry (see docs/clips.md).") )
            raise ProviderValidationError(_diagnostic(completed.stderr, "source inspection failed"))
        try:
            raw = json.loads(completed.stdout)
        except json.JSONDecodeError as error:
            raise ProviderValidationError("yt-dlp returned invalid source metadata") from error
        duration = raw.get("duration")
        # Generic direct-media extractors often omit duration. The downloaded
        # local file is probed before analysis and becomes authoritative.
        duration_seconds = float(duration) if isinstance(duration, (int, float)) and duration > 0 else None
        metadata = {"url": safe_url, "extractor": raw.get("extractor_key"), "id": raw.get("id"), "title": raw.get("title"), "uploader": raw.get("uploader"), "duration_seconds": duration_seconds, "webpage_url": raw.get("webpage_url") or safe_url}
        if isinstance(raw.get("language"), str) and raw["language"]:
            metadata["language"] = raw["language"]
        return metadata


def _stored_upload_metadata(url: str, upload_id: str) -> dict[str, object]:
    """Metadata for a finished upload, read with ffprobe from the stored file (the name the operator gave it is the title)."""
    import os
    from tubeforge.clipping.stored_upload import EXTENSIONS
    root = Path(os.environ.get("TUBEFORGE_CLIP_UPLOAD_ROOT") or "data/clip-uploads") / "sources"
    path = next((root / f"{upload_id}.{ext}" for ext in EXTENSIONS if (root / f"{upload_id}.{ext}").is_file()), None)
    if path is None:
        raise ProviderValidationError("the uploaded recording is no longer stored; upload it again")
    try:
        done = subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags=title", "-of", "json", str(path)],
                              capture_output=True, text=True, timeout=60, check=False)
        data = json.loads(done.stdout or "{}") if done.returncode == 0 else {}
        duration = float((data.get("format") or {}).get("duration"))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        raise ProviderValidationError("the uploaded recording could not be read") from error
    title = ((data.get("format") or {}).get("tags") or {}).get("title") or "Uploaded recording"
    return {"url": url, "extractor": "upload", "id": upload_id, "title": title, "uploader": None, "duration_seconds": duration, "webpage_url": url}


def _diagnostic(stderr: str, fallback: str) -> str:
    line = next((part.strip() for part in stderr.splitlines()[::-1] if part.strip()), fallback)
    return line[:1000]
