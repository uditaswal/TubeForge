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


def test_chat_and_steps_resolve_nested_cues_and_independent_stamp(tmp_path):
    script = tmp_path / "scenes.lf"
    script.write_text(
        '## c00 | Demo\n'
        '@chat {"h":"Chat","at":"design","msgs":[{"who":"you","t":"Question","at":"design"},'
        '{"who":"ai","t":"Answer","at":"reply"}],"stamp":"CLAUDE SAID SO"}\n'
        'Design, reply, then design.\n\n'
        '@steps {"h":"Steps","items":[{"t":"Measure","sub":"First","at":"measure"},'
        '{"t":"Test","at":"test"},{"t":"Review","at":"missing"}]}\nMeasure, then test.\n',
        encoding="utf-8",
    )
    beats = lf.parse_script(script)
    assert [beat.kind for beat in beats] == ["chat", "steps"]
    assert beats[0].params["msgs"][0]["at"] == "design"
    words = [
        {"b": beat, "w": word, "s": start, "e": start + 0.2}
        for beat, word, start in [
            (0, "Design,", 10.5), (0, "reply,", 11.5), (0, "design.", 12.5),
            (1, "Measure,", 14.25), (1, "test.", 15.25),
        ]
    ]
    scenes, _ = lf.resolve_cues(beats, words, [(10, 14), (14, 17)])
    assert scenes[0]["p"] == {
        "h": "Chat", "stamp": "CLAUDE SAID SO", "_t": 2.5,
        "msgs": [
            {"who": "you", "t": "Question", "_t": 0.5},
            {"who": "ai", "t": "Answer", "_t": 1.5},
        ],
    }
    assert scenes[1]["p"] == {
        "h": "Steps",
        "items": [
            {"t": "Measure", "sub": "First", "_t": 0.25},
            {"t": "Test", "_t": 1.25},
            {"t": "Review", "_t": None},
        ],
    }


def test_system_design_demo_builds_motion_timeline():
    import numpy as np

    folder = SCRIPT.parents[1] / "system-design-demo"
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    beats = lf.parse_script(folder / spec["script"])
    placed = [{"beat": beat.index, "start": i + 0.5} for i, beat in enumerate(beats)]
    voice = np.zeros(48000 * len(beats), dtype=np.float32)
    timeline = lf.build_timeline(beats, voice, placed, [], spec)
    assert timeline["theme"] == "motion"
    assert not spec["art"]
    assert [scene["kind"] for scene in timeline["scenes"]] == ["title", "chat", "steps", "arch", "code", "compare"]
    assert timeline["scenes"][4]["p"]["lang"] == "python"


KNOWN_SFX = {"tap", "error", "sms", "whoosh", "thud", "low", "click", "key", "tick", "rise",
             "tear", "shred", "alert", "crack", "fizz", "soft"}


def test_production_script_parses_and_every_sfx_cue_is_known():
    beats = lf.parse_script(SCRIPT)
    assert len(beats) > 80
    for b in beats:
        for cue in (b.params.get("sfx") or {}).values():
            assert cue in KNOWN_SFX, (b.index, cue)


def test_laravel_script_uses_known_kinds_cues_and_spec():
    import json
    folder = SCRIPT.parents[1] / "laravel"
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    beats = lf.parse_script(folder / spec["script"])
    kit = (SCRIPT.parents[3] / "src/tubeforge/rendering/tech/longform_kit.html").read_text(encoding="utf-8")
    assert spec["theme"] == "blueprint" and len(beats) > 50
    for b in beats:
        assert f"K.{b.kind}=" in kit, b.kind
        for cue in (b.params.get("sfx") or {}).values():
            assert cue in KNOWN_SFX, (b.index, cue)
        if b.kind == "image":
            assert b.params["img"] in spec["art"], b.params["img"]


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


def test_looped_track_trims_fade_out_and_has_no_dip_at_seams(tmp_path):
    import numpy as np
    import soundfile as sf
    t = np.arange(10 * 48000) / 48000
    tone = 0.3 * np.sin(2 * np.pi * 220 * t).astype(np.float32)
    tone[-3 * 48000:] *= np.linspace(1, 0, 3 * 48000, dtype=np.float32)  # song-style fade-out
    sf.write(str(tmp_path / "song.wav"), tone, 48000)
    bed = lf.looped_track(tmp_path / "song.wav", 40 * 48000)
    w = 24000
    level = 20 * np.log10(np.sqrt(np.mean(bed[: len(bed) // w * w].reshape(-1, w) ** 2, axis=1)) + 1e-9)
    body = level[2:-4]  # skip the bed's own fade-in/out
    assert len(bed) == 40 * 48000
    assert body.max() - body.min() < 4.0


def test_description_has_chapters_from_zero_and_music_credit():
    spec = {"youtube": {"summary": "S", "learn": ["a"], "hashtags": ["#x"]},
            "music": [{"credit": "Music: song by Artist"}], "description_extra": "SFX credit"}
    timeline = {"total": 120.0, "chapters": [{"id": "c00", "title": "Open", "t": 0.0}, {"id": "c01", "title": "Next", "t": 65.2}]}
    text = lf.description(spec, timeline)
    assert "0:00 Open" in text and "1:05 Next" in text
    assert "Music: song by Artist" in text and text.index("Credits") < text.index("#x")


def test_kokoro_engine_voices_chunks_locally_and_never_calls_google(tmp_path):
    import numpy as np

    class NoGoogle:
        def synthesize_chirp(self, *a, **k):
            raise AssertionError("Google must not be called for voice_engine kokoro")

    calls = []

    def fake_tts(text, voice):
        calls.append((text, voice))
        return np.zeros(2400, np.float32), 24000

    beats = [lf.Beat(0, "c00", "Intro", "title", {}, [("Hello there.", 0.3), ("Second part.", 0.2)])]
    folder = tmp_path / "voice"
    folder.mkdir()
    records = lf._synthesize_kokoro(beats, {"kokoro_voice": "am_michael"}, folder, tts=fake_tts, log=lambda *_: None)
    assert [r["wav"] for r in records] == ["b000_0.wav", "b000_1.wav"]
    assert calls == [("Hello there.", "am_michael"), ("Second part.", "am_michael")]
    lf._synthesize_kokoro(beats, {}, folder, tts=fake_tts, log=lambda *_: None)   # cached: no new calls
    assert len(calls) == 2
    with pytest.raises(AssertionError):
        lf.synthesize(beats, {"voice": "x", "language": "en-US"}, tmp_path, client=NoGoogle())


def test_end_screen_extends_timeline_and_is_clamped(tmp_path):
    import numpy as np
    p = tmp_path / "s.lf"
    p.write_text("## c00 | Open\n@title {}\nHello world.\n", encoding="utf-8")
    beats = lf.parse_script(p)
    placed = [{"beat": 0, "start": 0.4}]
    words = [{"b": 0, "s": 0.5, "e": 0.9, "w": "Hello"}]
    voice = np.zeros(int(48000 * 12.0), dtype="float32")  # 2 s narration + 10 s tail
    tl = lf.build_timeline(beats, voice, placed, words, {"end_screen": 10})
    assert tl["total"] == 12.0 and tl["end_screen"] == 10.0
    assert tl["scenes"][-1]["kind"] == "endscreen" and tl["scenes"][-1]["a"] == 2.0 and tl["scenes"][0]["b"] == 2.0
    assert lf.end_screen_seconds({"end_screen": 99}) == 20.0 and lf.end_screen_seconds({"end_screen": 1}) == 5.0
    assert lf.end_screen_seconds({}) == 0.0
    plain = lf.build_timeline(beats, voice[: 48000 * 2], placed, words, {})
    assert plain["total"] == 2.0 and all(s["kind"] != "endscreen" for s in plain["scenes"])


def test_curated_sfx_is_seeded_rights_gated_and_optional(tmp_path):
    lib = tmp_path / "data/assets-library/library"
    for rel in ("NEW SFX ALL/Whoosh/a.wav", "NEW SFX ALL/Whoosh/b.wav", "NEW SFX ALL/Whoosh/c.wav", "new one/Music/song.wav"):
        (lib / rel).parent.mkdir(parents=True, exist_ok=True)
        (lib / rel).write_bytes(b"x")
    catalogue = {"library": "data/assets-library/library", "families": {
        "whoosh": [{"path": f"NEW SFX ALL/Whoosh/{n}.wav"} for n in "abc"] + [{"path": "new one/Music/song.wav"}], "tap": []}}
    (tmp_path / "data/assets-library/curated-sfx.json").write_text(json.dumps(catalogue), encoding="utf-8")
    one = lf.curated_takes({"slug": "video-one"}, tmp_path, ["whoosh", "tap", "whoosh"])
    again = lf.curated_takes({"slug": "video-one"}, tmp_path, ["whoosh"])
    assert one["whoosh"] == again["whoosh"] and "tap" not in one and "Music" not in str(one["whoosh"])
    picks = {lf.curated_takes({"slug": f"v{i}"}, tmp_path, ["whoosh"])["whoosh"].name for i in range(12)}
    assert len(picks) > 1 and "song.wav" not in picks
    assert lf.curated_takes({"slug": "x"}, tmp_path / "nowhere", ["whoosh"]) == {}


def test_story_map_ids_and_chapters_match_the_script():
    """A typo in the running system map would silently leave a part dark for the rest of the film."""
    import json
    from pathlib import Path

    from tubeforge.pipeline import longform_tech as lf

    folder = Path(__file__).resolve().parents[1] / "config/longform-tech/system-design"
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    story = spec["story"]
    ids = {node["id"] for node in story["map"]["nodes"]}
    assert all(end in ids for edge in story["map"]["edges"] for end in edge)
    chapters = {beat.chapter for beat in lf.parse_script(folder / spec["script"])}
    assert set(story["chapters"]) == chapters - {"c00"}
    for chapter in story["chapters"].values():
        assert set(chapter.get("add", []) + chapter.get("focus", [])) <= ids


def test_hyphenated_tech_acronyms_blocked_in_onscreen_graphics_and_new_themes_present(tmp_path):
    from pathlib import Path
    from tubeforge.pipeline.longform_tech import Beat
    from tubeforge.pipeline.longform_verify import check_content

    bad = Beat(index=0, chapter="c01", chapter_title="Intro", kind="title",
               params={"h": "The first *D-S-A* course for the A-I era", "items": ["K-V Cache"]},
               chunks=[("Normal narration without numbers.", 0.0)])
    problems = check_content([bad], tmp_path)
    assert any("D-S-A" in p and "'DSA'" in p for p in problems)
    assert any("A-I" in p and "'AI'" in p for p in problems)
    assert any("K-V" in p and "'KV'" in p for p in problems)

    good = Beat(index=1, chapter="c01", chapter_title="Intro", kind="title",
                params={"h": "The first *DSA* course for the AI era", "items": ["KV Cache", "A-B testing"]},
                chunks=[("Normal narration without numbers.", 0.0)])
    assert check_content([good], tmp_path) == []

    kit = (Path(__file__).resolve().parents[1] / "src/tubeforge/rendering/tech/longform_kit.html").read_text(encoding="utf-8")
    for theme in ("theme-constellations", "theme-editorial-paper", "theme-circuit-obsidian", "theme-chalkboard-studio"):
        assert theme in kit
    for constellation in ("ORION", "URSA MAJOR", "CASSIOPEIA", "CYGNUS", "LYRA"):
        assert constellation in kit


def test_visual_variety_and_ai_slop_guardrail_and_series_thumbnails(tmp_path):
    from scripts.longform_tech.thumbnail import SERIES_THUMB_THEMES, series_page
    from tubeforge.pipeline.longform_tech import Beat
    from tubeforge.pipeline.longform_verify import check_visual_variety

    # Bullet-heavy slideshow (8 beats, 6 bullets, only 2 kinds) + AI cliché phrase MUST be flagged
    slop_beats = [
        Beat(index=0, chapter="c01", chapter_title="Intro", kind="title", params={"h": "Intro"},
             chunks=[("In today's fast-paced world, let's dive in.", 0.0)]),
    ] + [
        Beat(index=i, chapter="c02", chapter_title="Body", kind="bullets", params={"h": f"Point {i}"},
             chunks=[(f"Plain bullet {i}.", 0.0)])
        for i in range(1, 8)
    ]
    issues = check_visual_variety(slop_beats)
    assert any("generic AI-cliché phrase" in m for m in issues)
    assert any("plain text cards" in m for m in issues)
    assert any("distinct scene kinds" in m for m in issues)

    # Varied episode (8 beats, 5 distinct kinds, <= 25% plain cards, clean prose) passes cleanly
    rich_kinds = ["title", "arch", "code", "bench", "langs", "term", "bullets", "steps"]
    rich_beats = [
        Beat(index=i, chapter="c01", chapter_title="Run", kind=k, params={"h": f"Scene {i}"},
             chunks=[(f"Concrete engineering beat {i}.", 0.0)])
        for i, k in enumerate(rich_kinds)
    ]
    assert check_visual_variety(rich_beats) == []

    # Distinct series thumbnails render for every new theme
    for theme_name in ("constellations", "editorial-paper", "circuit-obsidian", "chalkboard-studio", "blueprint", "motion"):
        assert theme_name in SERIES_THUMB_THEMES
        html = series_page({"kicker": "DAY 2", "line1": "HASH MAPS", "line2": "AT SCALE", "badge": "CartPulse", "metric": "O(1)"}, theme=theme_name)
        assert SERIES_THUMB_THEMES[theme_name]["bg"] in html and "HASH MAPS" in html

    # HTML escaping and missing line1/line2 safety + unknown theme rejection
    escaped = series_page({"kicker": "A & B", "line1": "n < 100", "badge": "<script>x</script>"}, theme="editorial-paper")
    assert "A &amp; B" in escaped and "n &lt; 100" in escaped and "<script>" not in escaped
    with pytest.raises(ValueError, match="Unknown series thumbnail theme"):
        series_page({"line1": "X"}, theme="nonexistent-theme")


def test_table_and_arch_schema_guards_prevent_silent_drops(tmp_path):
    from tubeforge.pipeline.longform_tech import Beat
    from tubeforge.pipeline.longform_verify import check_content

    bad_table_cols = Beat(
        index=0, chapter="c01", chapter_title="T", kind="table",
        params={"h": "T", "cols": ["A", "B", "C", "D"], "rows": [["1", "2", "3", "4"]]},
        chunks=[("Table text.", 0.0)],
    )
    bad_table_wide = Beat(
        index=1, chapter="c01", chapter_title="T", kind="table",
        params={"h": "T", "rows": [["1", "2", "3", "4"]]},
        chunks=[("Wide table text.", 0.0)],
    )
    bad_arch = Beat(
        index=2, chapter="c02", chapter_title="A", kind="arch",
        params={"h": "A", "nodes": [{"id": "n1", "t": "N", "s": "dropped"}], "edges": [["n1", "n2", "e"]]},
        chunks=[("Arch text.", 0.0)],
    )
    issues = check_content([bad_table_cols, bad_table_wide, bad_arch], tmp_path)
    assert any("uses 'cols' instead of 'head'" in m for m in issues)
    assert any("without 'head' only renders 3 columns" in m for m in issues)
    assert any("uses 's' instead of 'sub'" in m for m in issues)
    assert any("must be a dict with 'a' and 'b' keys" in m for m in issues)


def test_committed_course_scripts_pass_content_gate_and_legacy_exempt():
    from tubeforge.pipeline.longform_tech import parse_script
    from tubeforge.pipeline.longform_verify import check_content

    repo = Path(__file__).resolve().parents[1]
    for slug in ("dsa-day02", "dsa-day03", "sd-ep01", "sd-ep02"):
        folder = repo / "config" / "longform-tech" / slug
        beats = parse_script(folder / "script.lf")
        assert check_content(beats, folder) == [], f"{slug} failed check_content"

    # Legacy scripts must not fail visual-variety gate
    for legacy in ("dsa-day01", "system-design"):
        folder = repo / "config" / "longform-tech" / legacy
        if (folder / "script.lf").is_file():
            beats = parse_script(folder / "script.lf")
            issues = check_content(beats, folder)
            assert not any("visual variety:" in m for m in issues), f"legacy {legacy} hit visual variety gate"


def test_mix_audio_validates_bed_below_voice_db(tmp_path, monkeypatch):
    import numpy as np
    from tubeforge.pipeline import longform_tech as lf

    monkeypatch.setattr(lf, "build_bed", lambda *a, **kw: (np.zeros(4800, dtype=np.float32), []))
    for bad_db in (-28.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="bed_below_voice_db"):
            lf.mix_audio(np.zeros(4800, dtype=np.float32), {"chapters": [], "sfx": []},
                         {"bed_below_voice_db": bad_db, "sfx_dir": "sfx"}, tmp_path, [], tmp_path)


def test_plans_hub_discovers_system_design_series_and_kit_contrast_fixes():
    from tubeforge.api.plans_hub import discover_plans

    repo = Path(__file__).resolve().parents[1]
    plans = discover_plans(repo)
    sd = [p for p in plans if p["path"].endswith("system-design-ai-era-series-plan.md")]
    assert len(sd) == 1 and sd[0]["category"] == "series"

    kit = (repo / "src/tubeforge/rendering/tech/longform_kit.html").read_text(encoding="utf-8")
    assert ".theme-editorial-paper table.gt td{color:var(--tx)}" in kit
    assert ".theme-editorial-paper .chat-msg.you{" in kit
    assert ".theme-editorial-paper .big{" in kit
    assert "p.kind==='queueing'" in kit
    assert "c.startsWith('theme-')" in kit


def test_teaching_quality_checks_pacing_cards_and_intuition():
    from tubeforge.pipeline.longform_verify import check_teaching_quality

    def beat(i, chapter, kind, params, text):
        return lf.Beat(i, chapter, "", kind, params, [(text, 0)])

    beats = [beat(0, "c00", "sketch", {}, "Opening."),
             beat(1, "c01", "code", {}, " ".join(["word"] * 81) + "."),
             beat(2, "c01", "table", {}, "A table."),
             beat(3, "c02", "sketch", {}, "Closing.")]
    issues = check_teaching_quality(beats)
    assert any("20%" in x for x in issues)
    assert any("timed reveals" in x for x in issues)
    assert any("sentence" in x for x in issues)
    assert any("intuition" in x for x in issues)


def test_teaching_quality_accepts_cues_and_intuition():
    from tubeforge.pipeline.longform_verify import check_teaching_quality
    beats = [lf.Beat(0, "c00", "", "sketch", {}, [("Open.", 0)]),
             lf.Beat(1, "c01", "", "toy", {"items": [{"at": "first"}, {"at": "next"}]},
                     [("First. Next.", 0)]),
             lf.Beat(2, "c01", "", "code", {}, [("Now code.", 0)]),
             lf.Beat(3, "c01", "", "sketch", {}, [("Continue.", 0)]),
             lf.Beat(4, "c02", "", "sketch", {}, [("End.", 0)])]
    assert check_teaching_quality(beats) == []


def test_teaching_gate_rejects_text_heavy_draft_only_when_opted_in(tmp_path, monkeypatch):
    from tubeforge.pipeline import longform_verify as verify

    monkeypatch.setattr(verify, "load_proofs", lambda folder: {})
    monkeypatch.setattr(verify, "needs_proof", lambda beat: "")
    beats = [lf.Beat(i, chapter, "", kind, {}, [("A short sentence.", 0)])
             for i, (chapter, kind) in enumerate([
                 ("c00", "title"), ("c01", "pointer"), ("c01", "compare"),
                 ("c01", "steps"), ("c01", "bullets"), ("c01", "table"),
                 ("c02", "sketch"), ("c02", "sketch")])]
    (tmp_path / "spec.json").write_text('{}', encoding="utf-8")
    assert not any("teaching quality" in issue or "intuition" in issue
                   for issue in verify.check_content(beats, tmp_path))
    (tmp_path / "spec.json").write_text('{"teaching_quality": true}', encoding="utf-8")
    issues = verify.check_content(beats, tmp_path)
    assert any("20%" in issue for issue in issues)
    assert any("intuition" in issue for issue in issues)


def test_teaching_pacing_and_box_label_boundaries():
    from tubeforge.pipeline.longform_verify import check_teaching_quality

    text = " ".join(["first second third."] * 27)
    def beat(kind, params, text=text):
        return lf.Beat(0, "c00", "", kind, params, [(text, 0)])

    assert any("timed reveals" in x for x in check_teaching_quality([beat("title", {"at": ["missing", "also missing"]})]))
    assert not any("timed reveals" in x for x in check_teaching_quality([beat("title", {"at": ["first", "second"]})]))
    assert not any("timed reveals" in x for x in check_teaching_quality([beat("chaos", {"nodes": ["A"], "steps": [{}, {}]})]))
    assert not any("timed reveals" in x for x in check_teaching_quality([beat("title", {}, " ".join(["word"] * 80))]))
    assert any("box label" in x for x in check_teaching_quality([beat("chaos", {"nodes": [" ".join(["long"] * 11)]}, "Short.")]))
    assert not any("box label" in x for x in check_teaching_quality([beat("arch", {"nodes": [{"t": " ".join(["label"] * 10)}]}, "Short.")]))


def test_teaching_readability_checks_each_original_paragraph(tmp_path):
    from tubeforge.pipeline.longform_verify import check_teaching_quality

    script = tmp_path / "script.lf"
    script.write_text('## c00 | Opening\n@title {}\n' + ' '.join(['word'] * 23) + '.\n\n'
                      + 'Short. Short. Short.\n', encoding="utf-8")
    beats = lf.parse_script(script)
    assert len(beats[0].paragraphs) == 2
    assert any("paragraph" in x for x in check_teaching_quality(beats))


def test_blackboard_annotations_and_array_steps_resolve_word_cues(tmp_path):
    script = tmp_path / "blackboard.lf"
    script.write_text(
        '## c00 | Demo\n@array {"cells":["A","B"],"groups":[{"label":"pair","cells":[0,1]}],'
        '"steps":[{"at":"swap","cells":["B","A"],"highlight":[0]}],'
        '"icons":[{"name":"database","x":20,"y":40,"at":"store"}],'
        '"write":[{"text":"Stored","at":"write"}],'
        '"pointer":{"x":70,"y":50,"dir":"left","at":"point"}}\n'
        'Swap, store, write, point.\n', encoding="utf-8")
    beats = lf.parse_script(script)
    words = [{"b": 0, "w": word, "s": i + 1, "e": i + 1.2}
             for i, word in enumerate(("swap", "store", "write", "point"))]
    scenes, _ = lf.resolve_cues(beats, words, [(1, 6)])
    p = scenes[0]["p"]
    assert [p["steps"][0]["_t"], p["icons"][0]["_t"], p["write"][0]["_t"], p["pointer"]["_t"]] == [0, 1, 2, 3]
    assert p["steps"][0]["cells"] == ["B", "A"]
    assert p["groups"][0]["cells"] == [0, 1]


def test_copy_assets_stages_blackboard_icon_library(tmp_path, monkeypatch):
    import shutil

    copied = []
    monkeypatch.setattr(shutil, "copy", lambda src, dst: copied.append((Path(src).name, Path(dst).name)))
    monkeypatch.setattr(shutil, "copytree", lambda *args, **kwargs: None)
    lf.copy_assets(Path(__file__).resolve().parents[1], tmp_path, tmp_path)
    assert ("chalk_icons.js", "chalk_icons.js") in copied
    assert ("story_map.js", "story_map.js") in copied


def test_chalk_icons_draw_incrementally_and_ignore_unknown_names():
    import shutil
    import subprocess

    node = shutil.which("node") or "/home/uditaswal/.nvm/versions/node/v24.19.0/bin/node"
    if not Path(node).is_file():
        pytest.skip("Node is needed for the icon drawing check")
    library = Path(__file__).resolve().parents[1] / "src/tubeforge/rendering/tech/chalk_icons.js"
    program = r'''
const fs = require('fs'), vm = require('vm');
class Node {
  constructor() { this.attrs = {}; this.children = []; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  append(n) { this.children.push(n); }
  querySelectorAll() { return this.children; }
}
global.window = {}; global.document = {createElementNS: () => new Node()};
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'));
const lib = window.ChalkIcons, icon = lib.build('laptop');
if (!['car','packet','pot'].every(n => lib.names.includes(n)) || lib.build('missing') !== null) throw Error('icon catalogue');
if (!icon.children.every(p => p.attrs.pathLength === '1')) throw Error('path lengths');
lib.draw(icon, 0.25);
if (icon.children[0].attrs['stroke-dashoffset'] !== '0.5' ||
    icon.children[1].attrs['stroke-dashoffset'] !== '1') throw Error('partial drawing');
lib.draw(icon, 1);
if (icon.children.some(p => p.attrs['stroke-dashoffset'] !== '0')) throw Error('finished drawing');
lib.draw(icon, 0);
if (icon.children.some(p => p.attrs['stroke-dashoffset'] !== '1')) throw Error('seek backwards');
'''
    subprocess.run([node, "-e", program, str(library)],
                   check=True, capture_output=True, text=True)


def test_hud_timeline_is_opt_in_and_snapshots_persist_across_chapters():
    import numpy as np

    beats = [
        lf.Beat(0, "c00", "Open", "title", {}, [("Start.", 0)]),
        lf.Beat(1, "c01", "Build", "title", {"hud": {"dock": [{"label": "Store", "choice": "memory"}]}}, [("Build.", 0)]),
        lf.Beat(2, "c01", "Build", "title", {"hud": {"rail": {"mode": "log", "items": [{"text": "Retry", "done": True}]}}}, [("Retry.", 0)]),
        lf.Beat(3, "c02", "Finish", "title", {}, [("End.", 0)]),
    ]
    placed = [{"beat": i, "start": float(i)} for i in range(4)]
    voice = np.zeros(48000 * 4, dtype=np.float32)
    spec = {"hud": True, "hud_chapters": {"c00": {"rail": {"mode": "numbers", "items": [{"label": "QPS", "value": "100"}]}},
                                            "c02": {"rail": {"mode": "minimap", "nodes": [{"id": "api"}], "active": "api"}}}}
    timeline = lf.build_timeline(beats, voice, placed, [], spec)
    scenes = timeline["scenes"]
    assert timeline["hud"] is True
    assert [s["hud"]["rail"]["mode"] for s in scenes] == ["numbers", "numbers", "log", "minimap"]
    assert scenes[0]["hud"]["dock"] == []
    assert all(s["hud"]["dock"] == [{"label": "Store", "choice": "memory"}] for s in scenes[1:])
    scenes[1]["hud"]["dock"][0]["choice"] = "disk"
    assert scenes[2]["hud"]["dock"][0]["choice"] == "memory"
    legacy = lf.build_timeline(beats, voice, placed, [], {"hud": False})
    assert "hud" not in legacy and all("hud" not in scene for scene in legacy["scenes"])


def test_hud_kit_reserves_stage_and_supports_all_rail_modes():
    kit = (Path(__file__).resolve().parents[1] / "src/tubeforge/rendering/tech/longform_kit.html").read_text(encoding="utf-8")
    assert "body.hud #stage" in kit and "overflow:hidden" in kit
    assert "hudScene!==k" in kit and "state=S.hud||{}" in kit
    assert all("r.mode==='" + mode + "'" in kit for mode in ("numbers", "minimap", "log"))
    assert "S.kind==='endscreen'" in kit


def test_hud_renderer_rebuilds_content_for_arbitrary_scene_order():
    import shutil
    import subprocess

    node = shutil.which("node") or "/home/uditaswal/.nvm/versions/node/v24.19.0/bin/node"
    if not Path(node).is_file():
        pytest.skip("Node is needed for the HUD check")
    kit = Path(__file__).resolve().parents[1] / "src/tubeforge/rendering/tech/longform_kit.html"
    program = r'''
const fs = require('fs'), vm = require('vm');
class Element {
  constructor() { this.children = []; this.style = {}; this.attrs = {}; this.textContent = ''; this.className = ''; this.classList = {add: s => {this.className += ' ' + s}}; }
  append(...items) { this.children.push(...items); }
  replaceChildren() { this.children = []; }
  setAttribute(k,v) { this.attrs[k] = v; }
  querySelector(s) { return this.parts[s]; }
}
const root = new Element(); root.parts = {'.hud-progress':new Element(), '.hud-rail':new Element(), '.hud-dock':new Element()};
global.document = {getElementById:()=>root, createElement:()=>new Element(), createElementNS:()=>new Element()};
global.el=(tag,cls)=>{const e=new Element(); e.className=cls||''; return e};
global.cl=(v,a,b)=>Math.min(b,Math.max(a,v));
global.SCENES=[{ch:'c01',kind:'title',hud:{rail:{mode:'numbers',items:[{label:'QPS',value:'100'}]},dock:['memory']}},
 {ch:'c01',kind:'title',hud:{rail:{mode:'minimap',nodes:[{id:'api',label:'API',x:50,y:50}],active:'api',decisions:[{text:'Cache',done:true}]},dock:['disk']}},
 {ch:'c02',kind:'title',hud:{rail:{mode:'log',items:[{text:'Retry',done:true}]},dock:[]}}];
const source=fs.readFileSync(process.argv[1],'utf8');
vm.runInThisContext(source.slice(source.indexOf('function hudText('), source.indexOf('/* ── engine ── */')));
const tl={chapters:[{id:'c01',title:'Build'},{id:'c02',title:'Finish'}]};
const rail=root.parts['.hud-rail'], dock=root.parts['.hud-dock'], bar=root.parts['.hud-progress'];
drawHud(tl, SCENES[1],1);
if (!rail.children.some(x=>x.textContent==='☑ Cache') || dock.children[0].textContent!=='disk') throw Error('minimap state');
const fill = n => bar.children[0].children[n].children[0].style.width;
if (fill(0)!=='100%' || fill(1)!=='0%') throw Error('progress segments');
if (bar.children[1].children.map(x=>x.textContent).join('|')!=='1 / 2|Build') throw Error('current chapter');
drawHud(tl, SCENES[2],2);
if (!rail.children.some(x=>x.textContent==='✓ Retry') || dock.children.length) throw Error('log state');
drawHud(tl, SCENES[0],0);
if (rail.children[1].children[1].textContent.trim()!=='100' || dock.children[0].textContent!=='memory') throw Error('seek back');
'''
    subprocess.run([node, "-e", program, str(kit)], check=True, capture_output=True, text=True)


def test_teaching_scene_parser_cues_and_sketch_snapshot(tmp_path):
    script = tmp_path / 'script.lf'
    script.write_text('## c00 | Build\n'
        '@sketch {"elements":[{"type":"text","text":"client","at":"client"}]}\nA client appears.\n'
        '@sketch {"keep":true,"elements":[{"type":"cross","at":"fails"}]}\nIt fails.\n'
        '@sketch {"keep":true,"elements":[{"type":"check","at":"fixed"}]}\nNow fixed.\n', encoding='utf-8')
    beats = lf.parse_script(script)
    words = [{'b': 0, 'w': 'client', 's': 1.0, 'e': 1.2},
             {'b': 1, 'w': 'fails', 's': 3.0, 'e': 3.2},
             {'b': 2, 'w': 'fixed', 's': 5.0, 'e': 5.2}]
    scenes, _ = lf.resolve_cues(beats, words, [(0, 2), (2, 4), (4, 6)])
    assert [e['type'] for e in scenes[2]['p']['elements']] == ['text', 'cross', 'check']
    assert all(e['_held'] for e in scenes[2]['p']['elements'][:2])
    assert scenes[2]['p']['elements'][2]['_t'] == 1.0
    assert len(scenes[0]['p']['elements']) == 1
    from tubeforge.pipeline import longform_verify as verify
    assert not verify.check_teaching_scenes(beats)


def test_teaching_scenes_validate_and_require_proofs():
    from tubeforge.pipeline import longform_verify as verify
    def beat(i, kind, params, text='Show this result.'):
        return lf.Beat(i, 'c01', '', kind, params, [(text, 0)])
    beats = [beat(0, 'evidence', {'type': 'quote', 'text': 'A quote', 'source': 'Source',
                                  'annotations': [{'type': 'underline', 'at': 'result'}]}),
             beat(1, 'scorecard', {'rows': ['A'], 'criteria': ['Fast'], 'stamps': [
                 {'row': 0, 'col': 0, 'value': 'pass', 'at': 'result'}]}),
             beat(2, 'trace', {'lines': ['x = 1'], 'steps': [{'line': 0, 'state': ['x = 1'], 'at': 'result'}],
                               'fail': {'target': 'reply', 'label': 'lost', 'at': 'result'}})]
    assert not verify.check_teaching_scenes(beats)
    assert all(verify.needs_proof(b) for b in beats)
    beats[0].params['annotations'][0]['at'] = 'missing'
    beats[1].params['stamps'][0]['row'] = 3
    beats[2].params['steps'][0]['line'] = 4
    problems = verify.check_teaching_scenes(beats)
    assert any('cue' in p for p in problems)
    assert any('stamp' in p for p in problems)
    assert any('steps' in p for p in problems)
    assert verify.check_teaching_scenes([beat(0, 'sketch', {'keep': True, 'elements': [{'type': 'check'}]})])


def test_parse_rejects_non_object_params(tmp_path):
    path = tmp_path / 'script.lf'
    path.write_text('## c00 | Open\n@trace []\nHello.\n', encoding='utf-8')
    with pytest.raises(lf.LongformError, match='JSON object'):
        lf.parse_script(path)


def test_concept_scene_contracts_and_demo():
    from tubeforge.pipeline import longform_verify as verify

    folder = Path(__file__).resolve().parents[1] / 'config/longform-tech/demo-blackboard'
    beats = lf.parse_script(folder / 'script.lf')
    assert not verify.check_teaching_scenes(beats)
    assert {b.kind for b in beats} >= {'sketch', 'evidence', 'scorecard', 'analogy', 'toy', 'trace', 'scale', 'formula', 'spectrum', 'chaos'}
    assert {b.params['mode'] for b in beats if b.kind == 'toy'} == {'lane', 'buckets', 'balance'}
    for kind, params in [
        ('analogy', {'object': 'phone', 'mappings': [{'everyday': 'name'}]}),
        ('toy', {'mode': 'buckets', 'buckets': ['A'], 'items': [{'label': 'x', 'bucket': 1}]}),
        ('toy', {'mode': 'lane', 'lanes': [{'label': 'A', 'item': 'car', 'duration': 0}]}),
        ('toy', {'mode': 'balance', 'steps': [{'state': 'A'}]}),
        ('scale', {'items': [{'label': 'A', 'value': 0}, {'label': 'B', 'value': 1}]}),
        ('formula', {'terms': []}),
        ('spectrum', {'left': 'A', 'right': 'B', 'markers': [{'label': 'x', 'position': 101}]}),
        ('chaos', {'nodes': ['A'], 'steps': [{'node': 1, 'label': 'fail'}]}),
    ]:
        beat = lf.Beat(0, 'c01', '', kind, params, [('An example.', 0)])
        assert verify.check_teaching_scenes([beat]), kind


def test_concept_scenes_seek_deterministically():
    import shutil
    import subprocess

    node = shutil.which('node') or '/home/uditaswal/.nvm/versions/node/v24.19.0/bin/node'
    if not Path(node).is_file():
        pytest.skip('Node is needed for the scene check')
    root = Path(__file__).resolve().parents[1]
    kit = root / 'src/tubeforge/rendering/tech/longform_kit.html'
    beats = lf.parse_script(root / 'config/longform-tech/demo-blackboard/script.lf')
    scenes, _ = lf.resolve_cues(beats, [], [(0, 10)] * len(beats))
    program = r'''
const fs=require('fs'),vm=require('vm');
class E {constructor(){this.children=[];this.style={cssText:''};this.textContent='';this.attrs={}} append(...x){this.children.push(...x)} setAttribute(k,v){this.attrs[k]=v}}
global.document={createElementNS:()=>new E()}; global.ChalkIcons={build:()=>new E(),draw:(n,p)=>n.setAttribute('draw',p)};
global.el=()=>new E(); global.TONE={cy:'cyan',grn:'green',amb:'yellow'};
global.cl=x=>Math.min(1,Math.max(0,x)); global.itemT=(s,x,i,n)=>typeof x._t==='number'?x._t:0.5+i;
global.K={};global.teachText=(p,t,s='')=>{const n=new E();n.textContent=String(t??'');n.style.cssText=s;p.append(n);return n};
const source=fs.readFileSync(process.argv[1],'utf8');
vm.runInThisContext(source.slice(source.indexOf('function conceptStage('),source.indexOf('/* ── title ── */')));
const scenes=JSON.parse(process.argv[2]);
for(const s of scenes.filter(x=>['analogy','toy','scale','formula','spectrum','chaos'].includes(x.kind))){
  const [root,update]=K[s.kind](s.p,{a:0,ve:10});
  update(0); const early=JSON.stringify(root); update(9); const late=JSON.stringify(root);
  update(0); if(JSON.stringify(root)!==early)throw Error(s.kind+' cannot seek backwards');
  update(9); if(JSON.stringify(root)!==late||early===late)throw Error(s.kind+' cannot seek forwards');
}
'''
    subprocess.run([node, '-e', program, str(kit), json.dumps(scenes)], check=True, capture_output=True, text=True)


def test_evidence_annotations_follow_measured_targets():
    import shutil
    import subprocess

    node = shutil.which('node') or '/home/uditaswal/.nvm/versions/node/v24.19.0/bin/node'
    if not Path(node).is_file():
        pytest.skip('Node is needed for the scene check')
    kit = Path(__file__).resolve().parents[1] / 'src/tubeforge/rendering/tech/longform_kit.html'
    program = r'''
const fs=require('fs'),vm=require('vm');
class E {
  constructor(){this.children=[];this.style={cssText:''};this.attrs={};this.offsetWidth=1000;this.offsetHeight=600;this.textContent=''}
  append(...nodes){this.children.push(...nodes)}
  setAttribute(k,v){this.attrs[k]=v}
  getBoundingClientRect(){return this.rect || {left:0,top:0,right:1000,bottom:600,width:1000,height:600}}
}
global.el=()=>new E(); global.document={createElementNS:()=>new E()};
global.K={};global.cl=x=>Math.max(0,Math.min(1,x));global.itemT=()=>1;
global.teachText=(parent,text,style='')=>{const n=new E();n.textContent=text;n.style.cssText=style;parent.append(n);return n};
const source=fs.readFileSync(process.argv[1],'utf8');
vm.runInThisContext(source.slice(source.indexOf('K.evidence='),source.indexOf('K.scorecard=')));
const [root,update]=K.evidence({type:'bar',title:'Counts',source:'Demo',data:[{label:'A',value:1},{label:'B',value:2}],annotations:[{type:'circle',x:75}]},{});
const card=root.children[0],chart=card.children[1],bar=chart.children[1].children[0],path=card.children[3].children[0];
bar.rect={left:650,top:200,right:850,bottom:500,width:200,height:300};
chart.children[0].children[0].rect={left:100,top:300,right:300,bottom:500,width:200,height:200};
update(2);const first=path.attrs.d;if(!first.startsWith('M750 188 A112 162'))throw Error(first);
bar.rect={left:600,top:180,right:800,bottom:480,width:200,height:300};update(2);
if(!path.attrs.d.startsWith('M700 168'))throw Error('mark did not follow target');
update(0);if(path.attrs['stroke-dashoffset']!=='1')throw Error('backward seek');
update(2);if(path.attrs['stroke-dashoffset']!=='0')throw Error('forward seek');
'''
    subprocess.run([node, '-e', program, str(kit)], check=True, capture_output=True, text=True)


def test_spectrum_marker_is_attached_to_bar():
    import shutil
    import subprocess

    node = shutil.which('node') or '/home/uditaswal/.nvm/versions/node/v24.19.0/bin/node'
    if not Path(node).is_file():
        pytest.skip('Node is needed for the scene check')
    kit = Path(__file__).resolve().parents[1] / 'src/tubeforge/rendering/tech/longform_kit.html'
    program = r'''
const fs=require('fs'),vm=require('vm');
class E {constructor(){this.children=[];this.style={cssText:''}} append(...n){this.children.push(...n)}}
global.el=()=>new E();global.K={};global.itemT=()=>1;
global.teachText=(p,t,s='')=>{const n=new E();n.textContent=t;n.style.cssText=s;p.append(n);return n};
const src=fs.readFileSync(process.argv[1],'utf8');
vm.runInThisContext(src.slice(src.indexOf('function conceptStage('),src.indexOf('/* ── title ── */')));
const [root,update]=K.spectrum({title:'Position',left:'A',right:'B',markers:[{label:'Example',position:35}]},{});
const bar=root.children[1].children[0],marker=bar.children[0];
if(marker.style.left!=='35%'||!marker.style.cssText.includes('top:50%'))throw Error('marker detached');
update(0);if(marker.style.opacity!==0)throw Error('early marker');
update(2);if(marker.style.opacity!==1)throw Error('late marker');
'''
    subprocess.run([node, '-e', program, str(kit)], check=True, capture_output=True, text=True)


def test_teaching_gate_refuses_charts_that_would_draw_another_episodes_example():
    from tubeforge.pipeline.longform_verify import check_teaching_quality

    beats = [lf.Beat(0, "c01", "", "array", {"h": "Bitmasks"}, [("Short.", 0)]),
             lf.Beat(1, "c01", "", "curve", {"kind": "queueing"}, [("Short.", 0)])]
    issues = check_teaching_quality(beats)
    assert any("own cells" in issue for issue in issues) and any("own axes" in issue for issue in issues)
    beats = [lf.Beat(0, "c01", "", "array", {"cells": [1]}, [("Short.", 0)]),
             lf.Beat(1, "c01", "", "curve", {"kind": "queueing", "xLabel": "Bytes", "yLabel": "Time", "curves": [{"values": [0, 1]}]}, [("Short.", 0)])]
    assert not any("cells" in issue or "axes" in issue for issue in check_teaching_quality(beats))
