"""The Chirp 3 HD adapter for narrated pipelines (media.voice.chirp_tts / chirp_uncached) and the long-form plan builder. No network, no key."""
from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np

from tubeforge.media import voice


def wav_bytes(seconds: float = 0.5, rate: int = 24000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1), out.setsampwidth(2), out.setframerate(rate)
        t = np.arange(int(seconds * rate)) / rate
        out.writeframes((0.3 * 32767 * np.sin(2 * np.pi * 220 * t)).astype("<i2").tobytes())
    return buffer.getvalue()


class FakeClient:
    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir, self.calls = cache_dir, []

    def synthesize_chirp(self, text, voice, language_code, speaking_rate, lexicon=None):
        self.calls.append((text, voice, language_code, speaking_rate))
        return type("Result", (), {"wav": wav_bytes()})()


def test_chirp_tts_returns_samples_and_passes_the_chirp_voice(tmp_path):
    client = FakeClient(tmp_path)
    samples, rate = voice.chirp_tts(client, language_code="hi-IN")("राम का नाम।", "hi-IN-Chirp3-HD-Enceladus")
    assert rate == 24000 and len(samples) == 12000 and samples.dtype == np.float32
    assert client.calls == [("राम का नाम।", "hi-IN-Chirp3-HD-Enceladus", "hi-IN", 1.0)]


def test_chirp_uncached_counts_only_lines_without_a_cache_file(tmp_path):
    from tubeforge.providers.voice import google_tts as g

    client = FakeClient(tmp_path)
    cached, fresh = "पहली पंक्ति।", "दूसरी पंक्ति।"
    key = g.chirp_cache_key(cached, "hi-IN-Chirp3-HD-Enceladus", "hi-IN", 1.0, [])
    (tmp_path / f"{key}.wav").write_bytes(wav_bytes())
    lines, chars, bad = voice.chirp_uncached(client, [cached, fresh], "hi-IN-Chirp3-HD-Enceladus", lexicon={})
    assert (lines, chars, bad) == (2, len(fresh), [])


def test_the_ramayan_plan_builds_and_stays_inside_the_documented_limits():
    from scripts.longform import build_plan
    from tubeforge.docu import schema

    plan = build_plan.build(Path("config/longform/ramayan-kab-hui"))
    assert plan.language == "hi" and plan.voice.startswith("hi-IN-Chirp3-HD-")
    assert plan.scenes[0].narration.startswith("क्या आपको पता है कि रामायण इतिहास में सच में हुई कब थी")
    assert "सब्सक्राइब" in plan.scenes[-1].narration
    assert not any(word in scene.narration for scene in plan.scenes for word in ("AI", "एआई"))
    assert schema.length_problems(plan, minimum=0, maximum=10**6) == []
