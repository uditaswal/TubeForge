import runpy
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from tubeforge.media import word_timing as timing
from tubeforge.rendering.illustrated import renderer


def word(text, start, end, scene=0, source="whisper"):
    return timing.AlignedWord(text, start, end, scene, source)


def test_caption_filter_follows_spoken_words_across_omission_and_pause():
    plan = SimpleNamespace(scenes=[SimpleNamespace(caption_lines=["Ek raja|aaya", "Phir gaya."]),
                                   SimpleNamespace(caption_lines=["Phir gaya."])])
    words = [word("एक", .4, .51), word("राजा", .52, .7), word("भी", .9, 1),
             word("आया।", 1.1, 1.42), word("फिर", 2.79, 3.1), word("गया।", 3.2, 3.51),
             word("फिर", 4.7, 5, 1), word("गया।", 5.2, 5.62, 1)]
    times = [(0, 4), (4, 6)]
    events = renderer.caption_events(plan, times, words)
    assert events == [(.4, 1.42, ["Ek raja", "aaya"]), (2.79, 3.51, ["Phir gaya."]),
                      (4.7, 5.62, ["Phir gaya."])]
    script = renderer.build_filter_script(plan, [], times, width=160, height=284, fps=24, events=events)
    assert script.count("gte(t,0.400)*lt(t,1.420)") == 2
    assert "gte(t,2.790)*lt(t,3.510)" in script


@pytest.mark.parametrize("words", [[], [word("एक", 1, 2, source="estimate")]])
def test_fallback_matches_old_split_and_logs(words, caplog):
    cues = renderer.phrase_timings(["a|a", "bbbb"], 1, 4.25, words)
    assert [(c.start, c.end) for c in cues] == pytest.approx([(1.1, 2.1), (2.1, 4.1)])
    assert "proportional caption split" in caplog.text
    assert not any(c.words for c in cues)


def test_mixed_scene_keeps_measured_phrases(caplog):
    words = [word("राजा", .43, .96), word("गया", 1.2, 2, source="estimate"), word("फिर", 2.8, 3)]
    cues = renderer.phrase_timings(["Raja", "gaya", "phir"], 0, 4, words)
    assert [(c.start, c.end) for c in cues] == [(.43, .96), (.96, 2.8), (2.8, 3)]
    assert "phrases 2-2" in caplog.text


def test_configured_local_alignment_uses_exact_line_offsets(tmp_path, monkeypatch):
    model = tmp_path / "models--Systran--faster-whisper-small/snapshots/abc"
    model.mkdir(parents=True)
    (model / "model.bin").touch()
    monkeypatch.setattr(timing, "configured_options", lambda: ("small", 2, 60))

    def load(path, threads):
        assert Path(path) == model and threads == 2
        return SimpleNamespace(align=lambda audio, text: [(text, .11, .31)])

    monkeypatch.setattr(timing, "WhisperLineAligner", load)
    result = timing.align_local_lines(None, [timing.LineSpan("बाद", 2, 3, 1)], cache_root=tmp_path,
                                      audio_16k=np.zeros(4 * timing.SAMPLE_RATE))
    assert result.words == (word("बाद", 2.06, 2.26, 1),)


def test_checker_reports_signed_boundary_errors_and_unmeasured(tmp_path, monkeypatch, capsys):
    cli = runpy.run_path(str(Path(__file__).parents[1] / "scripts/caption_sync_check.py"))
    wav = tmp_path / "voice.wav"
    with wave.open(str(wav), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(bytes(64000))
    rows = [dict(text="Ek|raja", spoken="एक राजा", start=0, end=1.2), dict(text="gaya", spoken="गया")]
    words = [word("एक", .4, .5, 1), word("राजा", .6, .9, 1), word("गया", 1.3, 1.8, 1)]

    def aligned(path, lines, **kwargs):
        assert path == wav and lines == [timing.LineSpan("एक राजा गया", 0, 2, 1)]
        return SimpleNamespace(words=words)

    monkeypatch.setattr(timing, "align_local_lines", aligned)
    assert cli["check"](wav, rows) == 0
    out = capsys.readouterr().out
    assert "-400\t+300\tsupplied" in out and "max_drift_ms=400 measured_phrases=2/2" in out
    words.clear()
    assert cli["check"](wav, rows) == 1
    assert "max_drift_ms=unavailable measured_phrases=0/2" in capsys.readouterr().out

def test_phrase_spanning_an_estimated_sentence_keeps_its_missing_edge(caplog):
    words = [word("राजा", .43, .96), word("गया", 1.2, 2, source="estimate")]
    cue, = renderer.phrase_timings(["Raja gaya"], 0, 4, words)
    assert (cue.start, cue.end, cue.timing_source) == (.43, 2, "partial")
    assert "missing word timing at a caption edge" in caplog.text
