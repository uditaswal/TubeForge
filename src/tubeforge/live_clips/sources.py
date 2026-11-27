"""The live source boundary: a provider turns a public reference into ffmpeg input arguments.

Tests and the acceptance run inject controlled local sources through ``FixtureProvider``; it is only offered when
``TUBEFORGE_LIVE_FIXTURES`` points at a folder, never on a normal stack.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from tubeforge.clipping.source import validate_source_url, youtube_extractor_arguments
from tubeforge.core import runtime_settings
from tubeforge.core.errors import ProviderValidationError


class SourceOffline(Exception):
    """The creator is not live right now (not an error)."""


class SourceError(Exception):
    """The source could not be opened (network, expired link, provider failure)."""


@dataclass(frozen=True)
class StreamHandle:
    input_args: tuple[str, ...]                 # ffmpeg input options, ending in -i <input>
    codec_args: tuple[str, ...] = ("-c", "copy")
    map_args: tuple[str, ...] = ("-map", "0:v:0", "-map", "0:a:0?")   # a synthetic source with a second input maps its audio from input 1
    title: str | None = None
    expires_at: float | None = None             # epoch seconds after which the resolved URL stops working


class LiveSourceProvider(Protocol):
    name: str

    def can_handle(self, ref: str) -> bool: ...
    def resolve(self, ref: str) -> StreamHandle: ...


class DirectUrlProvider:
    """A public HTTP(S) media or HLS URL, opened by ffmpeg with reconnect options."""
    name = "direct"

    def can_handle(self, ref: str) -> bool:
        try:
            validate_source_url(ref)
        except ProviderValidationError:
            return False
        return True

    def resolve(self, ref: str) -> StreamHandle:
        try:
            url = validate_source_url(ref)
        except ProviderValidationError as error:
            raise SourceError(str(error)) from error
        return StreamHandle(("-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5", "-rw_timeout", "15000000", "-i", url))


def controlled_stream_args(*, seconds: int | None = None, size: str = "320x180", rate: int = 25, bursts: list | None = None,
                           tones: list | None = None) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A synthetic live stream whose every moment can be recognised from the media alone.

    Video: a white bar sweeps left to right every 10 s of stream time (so a frame's bar position tells its stream time
    modulo 10 s) and the whole frame flashes white for 0.3 s at the start of each 5 s period. Audio: a 880 Hz beep at the
    same instants. Real time (``-re``), so recording it behaves like a live stream.
    """
    video = f"nullsrc=s={size}:r={rate},geq=lum='if(lt(mod(T,5),0.3),235,if(between(X,mod(T,10)/10*W-6,mod(T,10)/10*W+6),235,40))':cb=128:cr=128"
    if bursts is not None or tones is not None:
        # An event timeline instead of the plain beeps: a quiet bed, loud bursts [[start, seconds], ...] and 2 kHz "speech marker"
        # tones [[start, seconds], ...] (the controlled stand-in for spoken words; see analysis.ToneTranscriber).
        loud = "+".join(f"between(t,{float(a)},{float(a) + float(d)})" for a, d in (bursts or [])) or "0"
        marks = "+".join(f"between(t,{float(a)},{float(a) + float(d)})" for a, d in (tones or [])) or "0"
        audio = f"aevalsrc='0.01*sin(2*PI*220*t)+0.5*sin(2*PI*660*t)*({loud})+0.4*sin(2*PI*2000*t)*({marks})':s=16000:c=mono"
    else:
        audio = "aevalsrc='0.6*sin(2*PI*880*t)*lt(mod(t,5),0.3)':s=16000:c=mono"
    limit = ("-t", str(seconds)) if seconds else ()
    inputs = ("-re", "-f", "lavfi", *limit, "-i", video, "-re", "-f", "lavfi", *limit, "-i", audio)
    codecs = ("-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-g", str(rate), "-keyint_min", str(rate), "-sc_threshold", "0",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k")
    return inputs, codecs


class FixtureProvider:
    """Controlled local sources for tests. ``fixture:<name>`` reads ``<dir>/<name>.json``:
    ``{"online": true, "seconds": 30}`` (``seconds`` ends the stream by itself, which looks like a disconnect)."""
    name = "fixture"

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    def can_handle(self, ref: str) -> bool:
        return ref.startswith("fixture:") and "/" not in ref and ".." not in ref

    def resolve(self, ref: str) -> StreamHandle:
        path = self.directory / f"{ref.split(':', 1)[1]}.json"
        try:
            spec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise SourceError("the fixture source is not configured") from None
        if not spec.get("online", True):
            raise SourceOffline("the fixture source is offline")
        if spec.get("fail"):
            raise SourceError(str(spec["fail"]))
        inputs, codecs = controlled_stream_args(seconds=spec.get("seconds"), bursts=spec.get("bursts"), tones=spec.get("tones"))
        expires = time.time() + float(spec["expires_in"]) if spec.get("expires_in") else None   # a link that stops working, like a signed URL
        return StreamHandle(inputs, codecs, title=spec.get("title") or "Controlled stream", map_args=("-map", "0:v:0", "-map", "1:a:0"), expires_at=expires)


_OFFLINE = re.compile(r"(is offline|not currently live|currently offline|not live|no live stream|stream is offline)", re.I)


class YtDlpLiveProvider:
    """A public Twitch or Kick channel: yt-dlp (already a TubeForge dependency) resolves the channel to its live HLS address.

    A channel that is not live is ``SourceOffline``; anything else that goes wrong is ``SourceError`` with a short reason.
    The address it returns is signed and expires, so the recorder re-resolves it before it lapses.
    """

    def __init__(self, name: str, hosts: tuple[str, ...], executable: str | None = None) -> None:
        self.name, self.hosts = name, hosts
        self.executable = executable or os.environ.get("TUBEFORGE_YTDLP") or "yt-dlp"

    def can_handle(self, ref: str) -> bool:
        try:
            parts = urlsplit(validate_source_url(ref.strip()))
        except (ValueError, ProviderValidationError):
            return False
        host = (parts.hostname or "").lower()
        return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in self.hosts) and len(parts.path.strip("/")) > 0

    def resolve(self, ref: str) -> StreamHandle:
        timeout = int(runtime_settings.shared().value("live_clips.resolve_timeout_seconds", 60))
        try:
            done = subprocess.run([self.executable, "--no-warnings", "--no-playlist", "--socket-timeout", str(timeout), "-g", "-f", "best[protocol^=m3u8]/best", ref.strip()],
                                  capture_output=True, text=True, timeout=timeout, check=False)
        except FileNotFoundError:
            raise SourceError("yt-dlp is not installed on the recorder") from None
        except subprocess.TimeoutExpired:
            raise SourceError("the platform did not answer in time") from None
        text = (done.stderr or "") + (done.stdout or "")
        if done.returncode != 0:
            if _OFFLINE.search(text):
                raise SourceOffline("the channel is not live")
            reason = next((line.strip() for line in reversed(text.splitlines()) if line.strip()), "yt-dlp failed")
            raise SourceError(re.sub(r"https?://\S+", "<link>", reason)[:200])
        url = next((line.strip() for line in done.stdout.splitlines() if line.strip().startswith("http")), "")
        if not url:
            raise SourceOffline("the channel is not live")
        expires = None
        match = re.search(r"[?&](?:expires|expire|exp)=(\d{9,11})", url)
        if match:
            expires = float(match.group(1))
        return StreamHandle(("-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5", "-rw_timeout", "15000000", "-i", url), expires_at=expires)


class YouTubeLiveProvider(YtDlpLiveProvider):
    """Resolve only currently live YouTube HLS, including separate video/audio inputs.

    Capture starts at the live edge, never at the beginning of a long broadcast. The
    existing recorder supervises expiry/reconnect and copies streams without encoding.
    """

    def __init__(self, executable: str | None = None) -> None:
        super().__init__("youtube", ("youtube.com", "youtu.be"), executable)

    def resolve(self, ref: str) -> StreamHandle:
        if not self.can_handle(ref):
            raise SourceError("Use a public HTTPS YouTube live video or channel link")
        ref = ref.strip()
        parts = urlsplit(ref)
        path = parts.path.rstrip("/")
        if parts.hostname.endswith("youtube.com") and (re.fullmatch(r"/@[^/]+", path) or re.fullmatch(r"/(?:channel|c|user)/[^/]+", path)):
            ref = parts._replace(path=path + "/live", query="", fragment="").geturl()
        timeout = int(runtime_settings.shared().value("live_clips.resolve_timeout_seconds", 60))
        try:
            done = subprocess.run([
                self.executable, "--dump-single-json", "--skip-download", "--no-playlist", "--no-warnings",
                "--socket-timeout", str(timeout), "--retries", "0", "--extractor-retries", "0",
                *youtube_extractor_arguments(), ref,
            ], capture_output=True, text=True, timeout=timeout, check=False)
        except FileNotFoundError:
            raise SourceError("yt-dlp is not installed on the recorder") from None
        except subprocess.TimeoutExpired:
            raise SourceError("YouTube did not answer before the configured resolution deadline") from None
        if done.returncode:
            if _OFFLINE.search(done.stderr or "") or re.search(r"(will begin in|live event will begin|premieres in)", done.stderr or "", re.I):
                raise SourceOffline("The YouTube source is not live")
            # Extractor diagnostics may contain signed addresses or account details.
            raise SourceError("YouTube could not open this public live stream; it may be restricted or temporarily unavailable")
        try:
            info = json.loads(done.stdout)
        except (ValueError, TypeError):
            raise SourceError("YouTube returned invalid stream metadata") from None
        if not isinstance(info, dict):
            raise SourceError("YouTube returned invalid stream metadata")
        status = info.get("live_status")
        if status != "is_live" and not (status is None and info.get("is_live") is True):
            raise SourceOffline("The YouTube source is not currently live")
        formats = info.get("formats")
        if not isinstance(formats, list):
            raise SourceError("YouTube did not provide live HLS media")
        hls = [f for f in formats if isinstance(f, dict) and str(f.get("protocol", "")).startswith("m3u8") and isinstance(f.get("url"), str)]
        # Keep H.264/AAC stream copy compatible with the recorder's MPEG-TS buffer.
        videos = [f for f in hls if str(f.get("vcodec", "")).startswith(("avc1", "h264"))
                  and isinstance(f.get("height"), (int, float)) and 0 < f["height"] <= 1080]
        if not videos:
            raise SourceError("YouTube did not provide compatible H.264 live HLS video")
        video = max(videos, key=lambda f: f["height"])
        compatible_audio = lambda f: f.get("acodec") is None or str(f.get("acodec", "")).startswith(("mp4a", "aac"))
        inputs = [video]
        maps = ("-map", "0:v:0", "-map", "0:a:0")
        if video.get("acodec") == "none" or video.get("acodec") is None:
            audio = [f for f in hls if f.get("vcodec") == "none" and compatible_audio(f)]
            if not audio:
                raise SourceError("YouTube did not provide compatible live HLS audio")
            inputs.append(audio[-1])
            maps = ("-map", "0:v:0", "-map", "1:a:0")
        elif not compatible_audio(video):
            raise SourceError("YouTube did not provide compatible live HLS audio")
        read_timeout = int(runtime_settings.shared().value("live_clips.read_timeout_seconds", 15))
        args: list[str] = []
        expiries: list[float] = []
        for index, media in enumerate(inputs):
            try:
                url = validate_source_url(media["url"])
                if urlsplit(url).scheme != "https":
                    raise ProviderValidationError("HTTPS is required")
            except (ProviderValidationError, ValueError):
                raise SourceError("YouTube returned an invalid public media address") from None
            if index:
                # HLS renditions share a broadcast clock; keep their relative start.
                args += ["-isync", "0"]
            args += ["-rw_timeout", str(read_timeout * 1_000_000), "-live_start_index", "-2", "-i", url]
            match = re.search(r"(?:[?&](?:expires|expire|exp)=|/expire/)(\d{9,11})", url)
            if match:
                expiries.append(float(match.group(1)))
        return StreamHandle(tuple(args), map_args=maps, title=str(info.get("title") or "YouTube live")[:200],
                            expires_at=min(expiries) if expiries else None)


def providers() -> list[LiveSourceProvider]:
    found: list[LiveSourceProvider] = []
    fixtures = os.environ.get("TUBEFORGE_LIVE_FIXTURES")
    if fixtures:
        found.append(FixtureProvider(Path(fixtures)))
    found.append(YtDlpLiveProvider("twitch", ("twitch.tv",)))
    found.append(YtDlpLiveProvider("kick", ("kick.com",)))
    found.append(YouTubeLiveProvider())
    found.append(DirectUrlProvider())
    return found


def provider_for(ref: str) -> LiveSourceProvider | None:
    return next((item for item in providers() if item.can_handle(ref)), None)


def display_host(ref: str) -> str:
    return urlsplit(ref).hostname or ref[:60]
