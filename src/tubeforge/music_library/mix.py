"""Lay a chosen track under a clip's audio: normalised, faded in and out, ducked while the narration speaks, then loudness-matched."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path


def probe(clip: Path, ffprobe: str = "ffprobe") -> tuple[float, bool]:
    done = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(clip)], capture_output=True, text=True, check=True, timeout=60)
    data = json.loads(done.stdout)
    return float(data["format"]["duration"]), any(s.get("codec_type") == "audio" for s in data.get("streams", []))


def graph(duration: float, *, has_audio: bool, music_db: float = -9.0, fade_in: float = 1.5, fade_out: float = 3.0, start: float = 0.0, duck: bool = True,
          target_lufs: float = -14.0) -> str:
    """The filter_complex string. The music is first levelled to a fixed -26 LUFS so every track starts equal, then ``music_db`` dB is added."""
    fade_out = min(fade_out, duration / 3)
    music = (f"[1:a]aresample=48000,atrim=0:{duration + start:.3f},asetpts=PTS-STARTPTS,loudnorm=I=-26:TP=-3:LRA=7,volume={music_db}dB,"
             f"adelay={int(start * 1000)}|{int(start * 1000)},afade=t=in:st={start:.3f}:d={fade_in:.2f},afade=t=out:st={max(0.0, duration - fade_out):.3f}:d={fade_out:.2f}")
    if not has_audio:
        return music + f",loudnorm=I={target_lufs}:TP=-1.5:LRA=9[a]"
    if duck:
        return (music + "[m];[0:a]aresample=48000,asplit=2[v][k];[m][k]sidechaincompress=threshold=0.02:ratio=9:attack=20:release=450[md];"
                f"[v][md]amix=inputs=2:duration=first:normalize=0,loudnorm=I={target_lufs}:TP=-1.5:LRA=9[a]")
    return music + f"[m];[0:a]aresample=48000[v];[v][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I={target_lufs}:TP=-1.5:LRA=9[a]"


def add_music(clip: Path, track: Path, out: Path, *, ffmpeg: str = "ffmpeg", **options) -> Path:
    """Write ``out``: the clip's video untouched, its audio plus the track. A track shorter than the clip is looped."""
    duration, has_audio = probe(clip)
    command = [ffmpeg, "-y", "-v", "error", "-i", str(clip), "-stream_loop", "-1", "-i", str(track), "-filter_complex", graph(duration, has_audio=has_audio, **options),
               "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-t", f"{duration:.3f}", "-movflags", "+faststart", str(out)]
    pending = out.with_suffix(".part.mp4")
    command[-1] = str(pending)
    done = subprocess.run(command, capture_output=True, text=True, timeout=1800)
    if done.returncode:
        raise RuntimeError(f"ffmpeg failed: {done.stderr[-500:]}")
    pending.replace(out)
    return out
