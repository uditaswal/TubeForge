"""Deterministic input repair: pure functions, no providers."""
from tubeforge.batch_plans import BatchShort, parse_batch
from tubeforge.pipeline.input_repair import repair_illustrated_plan, repair_short_input
from tubeforge.rendering.illustrated.schema import IllustratedPlan


def test_short_repairs_report_notes_and_never_mutate_input():
    raw = {"title": "  Bhishma​ vow  ", "id": "", "profile": " Illustrated ", "style_preset": "Mahabharat_Epic",
           "length_s": "120s", "junk": 1, "hook": "ok"}
    before = dict(raw)
    fixed, notes = repair_short_input(raw, known_fields={"title", "id", "profile", "style_preset", "length_s", "hook"})
    assert raw == before
    assert fixed["title"] == "Bhishma vow" and fixed["id"] == "bhishma-vow"
    assert fixed["profile"] == "illustrated" and fixed["style_preset"] == "mahabharat-epic"
    assert fixed["length_s"] == 90 and "junk" not in fixed
    assert len(notes) >= 6 and all(isinstance(n, str) for n in notes)


def test_a_clean_short_is_returned_unchanged_with_no_notes():
    raw = {"id": "a-b", "title": "A B", "length_s": 45, "profile": "kahani"}
    assert repair_short_input(raw, known_fields=set(raw)) == (raw, [])


def test_batch_import_fixes_trivial_input_and_still_fails_structure_with_a_line():
    plan = parse_batch("## One\n```yaml\nid: one\ntitle: One\nconcept: c\nprofile: Illustrated \nstyle_preset: Mahabharat-Epic\n```\n")
    assert not plan.errors and plan.shorts[0].profile == "illustrated" and plan.shorts[0].style_preset == "mahabharat-epic"
    assert any("written as" in w.message for w in plan.warnings)
    bad = parse_batch("## One\n```yaml\nid: one\ntitle: One\nconcept: c\nstyle_preset: no-such\n```\n")
    assert bad.errors and bad.errors[0].line >= 1
    assert "mahabharat-epic" in bad.errors[0].message and "unknown style_preset" in bad.errors[0].message
    worse = parse_batch("## One\n```yaml\nid: one\ntitle: One\nconcept: c\naudio_preset: nope\n```\n")
    assert "unknown audio_preset" in worse.errors[0].message and "standard" in worse.errors[0].message


def test_existing_short_payload_keeps_its_exact_keys_without_presets():
    dumped = BatchShort(id="x", title="X", concept="c").model_dump(mode="json")
    assert "style_preset" not in dumped and "audio_preset" not in dumped


def _plan(captions):
    scene = {"narration": "नमस्ते दोस्तों।", "caption_lines": captions,
             "image_prompt": "a river", "dramatic": False, "source_ids": []}
    return {"title": "T", "voice": "hm_omega", "scenes": [dict(scene) for _ in range(4)], "sources": [], "series_name": "", "part": None}


def test_illustrated_plan_captions_are_rewrapped_and_cleaned_so_the_schema_accepts_them():
    raw = _plan(["Raja Shantanu ne Ganga ko bas ek baar dekha aur seedha simp ban gaye", "It's 50% done: {go}|ok;"])
    with __import__("pytest").raises(Exception):
        IllustratedPlan.model_validate(raw)
    fixed, notes = repair_illustrated_plan(raw)
    plan = IllustratedPlan.model_validate(fixed)
    for phrase in plan.scenes[0].caption_lines:
        lines = phrase.split("|")
        assert 1 <= len(lines) <= 2 and all(0 < len(line) <= 24 for line in lines)
    assert " ".join(w for p in plan.scenes[0].caption_lines for w in p.replace("|", " ").split()).startswith("Raja Shantanu ne Ganga ko")
    assert not any(ch in "".join(plan.scenes[0].caption_lines) for ch in "'%:{};")
    assert any("re-wrapped" in n for n in notes) and any("scene 1" in n for n in notes)
    assert raw["scenes"][0]["caption_lines"][0].startswith("Raja")   # input untouched


def test_illustrated_plan_already_valid_is_unchanged():
    raw = _plan(["Ek raja ne saat bache|nadi mein behte dekhe,"])
    fixed, notes = repair_illustrated_plan(raw)
    assert fixed == raw and notes == []
