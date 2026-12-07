import json
from pathlib import Path

import pytest

from tubeforge.pipeline import longform_tech as lf

SCRIPT = Path(__file__).resolve().parents[1] / "config/longform-tech/observability/script.lf"


def test_parse_script_reads_chapters_beats_and_params(tmp_path):
    p = tmp_path / "s.lf"
    p.write_text('## c00 | Open\n@title {"text":"Hi","at":"world"}\nHello [pause short] world.\n\n'
                 '## c01 | Next\n@stat {}\nOne two.\n', encoding="utf-8")
    beats = lf.parse_script(p)
    assert [(b.chapter, b.kind) for b in beats] == [("c00", "title"), ("c01", "stat")]
    assert beats[0].chapter_title == "Open" and beats[0].params["at"] == "world"
    assert beats[0].chunks == [("Hello", lf.PAUSES["pause short"]), ("world.", 0.0)]


def test_parse_script_rejects_bad_json_and_empty_beats(tmp_path):
    p = tmp_path / "s.lf"
    p.write_text("## c00 | A\n@title {bad}\nText\n", encoding="utf-8")
    with pytest.raises(lf.LongformError, match="bad JSON"):
        lf.parse_script(p)
    p.write_text("## c00 | A\n@title {}\n\n@stat {}\nText\n", encoding="utf-8")
    with pytest.raises(lf.LongformError, match="no narration"):
        lf.parse_script(p)


def test_split_chunks_caps_words_at_sentence_ends():
    sentence = " ".join(["word"] * 20) + "."
    chunks = lf.split_chunks(" ".join([sentence] * 4))
    assert all(len(text.split()) <= lf.MAX_CHUNK_WORDS for text, _ in chunks)
    assert len(chunks) == 2 and chunks[0][1] == pytest.approx(0.12)


def test_find_cue_matches_prefix_after_index():
    words = [{"w": w} for w in ["The", "logs,", "and", "logging", "metrics"]]
    assert lf.find_cue(words, "log", 0) == 1
    assert lf.find_cue(words, "log", 2) == 3
    assert lf.find_cue(words, "traces", 0) is None


KNOWN_SFX = {"tap", "error", "sms", "whoosh", "thud", "low", "click", "key", "tick", "rise",
             "tear", "shred", "alert", "crack", "fizz", "soft"}


def test_production_script_parses_and_every_sfx_cue_is_known():
    beats = lf.parse_script(SCRIPT)
    assert len(beats) > 80
    for b in beats:
        for cue in (b.params.get("sfx") or {}).values():
            assert cue in KNOWN_SFX, (b.index, cue)


def test_music_plan_assigns_listed_chapters_and_default(monkeypatch):
    import numpy as np
    loaded = []
    monkeypatch.setattr("tubeforge.pipeline.tech_short.find_music", lambda name, roots: name)
    monkeypatch.setattr("tubeforge.rendering.shorts.audio.load_track_bed",
                        lambda path, n, **k: (loaded.append(path), np.ones(n, np.float32))[1])
    spec = {"music": [{"file": "main.mp3"}, {"file": "tense.mp3", "chapters": ["c02"]}]}
    chapters = [{"id": "c00", "t": 0.0}, {"id": "c01", "t": 1.0}, {"id": "c02", "t": 2.0}, {"id": "c03", "t": 3.0}]
    _, used = lf.build_bed(spec, [], 4.0, chapters)
    assert [u["file"] for u in used] == ["main.mp3", "tense.mp3", "main.mp3"]
    assert [(u["from"], u["to"]) for u in used] == [(0.0, 2.0), (2.0, 3.0), (3.0, 4.0)]
