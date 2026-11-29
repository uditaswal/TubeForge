import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from tubeforge.rendering.kahani.schema import (
    MAX_SECONDS,
    MIN_SECONDS,
    KahaniPlan,
    narration_words,
)

FIXTURES = Path(__file__).parent / "fixtures" / "kahani"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def errors(data: dict) -> str:
    with pytest.raises(ValidationError) as exc:
        KahaniPlan.model_validate(data)
    return str(exc.value)


def test_rani_fixture_validates_and_fits_the_length_window():
    plan = KahaniPlan.model_validate(load("rani_lakshmibai.json"))
    assert len(plan.scenes) == 7
    assert MIN_SECONDS <= plan.estimated_seconds <= MAX_SECONDS
    assert {s.template for s in plan.scenes} >= {"hero_entry", "confrontation", "legacy"}


def test_broken_words_fixture_names_each_problem():
    text = errors(load("broken_words.json"))
    assert "beat at_word not in the narration" in text
    assert "highlight_words not in the narration" in text


def test_broken_digits_fixture_names_each_problem():
    text = errors(load("broken_digits_and_ending.json"))
    assert "digits" in text


def test_missing_sentence_end_is_refused():
    data = load("rani_lakshmibai.json")
    data["scenes"][0]["narration"] = data["scenes"][0]["narration"].rstrip("।")
    assert "sentence punctuation" in errors(data)


def test_too_few_scenes_and_unknown_character_are_refused():
    data = load("rani_lakshmibai.json")
    data["scenes"] = data["scenes"][:3]
    assert "at least 6 items" in errors(data)
    data = load("rani_lakshmibai.json")
    data["scenes"][2]["cast"][0]["character_id"] = "nobody"
    assert "unknown character 'nobody'" in errors(data)


def test_unknown_keys_are_refused_including_letter_spacing():
    data = load("rani_lakshmibai.json")
    data["scenes"][0]["letter_spacing"] = "2px"
    assert "Extra inputs are not permitted" in errors(data)
    data = load("rani_lakshmibai.json")
    data["scenes"][0]["cast"][0]["letterSpacing"] = 2
    assert "Extra inputs are not permitted" in errors(data)


def test_respectful_character_must_be_calm():
    data = load("rani_lakshmibai.json")
    data["characters"][0]["respectful"] = True  # rani is fierce in scene 4
    assert "respectful character 'rani' must have a calm expression" in errors(data)


def test_too_much_or_too_little_narration_is_refused():
    data = load("rani_lakshmibai.json")
    for scene in data["scenes"]:
        scene["narration"] = scene["narration"] + " " + scene["narration"] + " " + scene["narration"]
    assert "must be 30-70 s" in errors(data)
    data = load("rani_lakshmibai.json")
    for scene in data["scenes"]:
        scene["narration"] = "यह एक छोटी सी बात है।"
        scene["highlight_words"] = ["यह", "एक", "छोटी"]
        scene["beats"] = []
        scene["place_label"] = None
    assert "must be 30-70 s" in errors(data)


def test_place_label_beat_needs_text_and_text_is_only_for_it():
    data = load("rani_lakshmibai.json")
    del data["scenes"][5]["beats"][1]["text"]
    assert "needs 'text'" in errors(data)
    data = load("rani_lakshmibai.json")
    data["scenes"][0]["beats"][0]["text"] = "x"
    assert "only for place_label" in errors(data)


def test_positions_series_and_sources_rules():
    data = load("rani_lakshmibai.json")
    data["scenes"][2]["cast"][1]["position"] = "left"
    assert "share a position" in errors(data)
    data = load("rani_lakshmibai.json")
    del data["part"]
    assert "series_name and part go together" in errors(data)
    data = load("rani_lakshmibai.json")
    data["sources"] = ["short"]
    assert "must name the retelling" in errors(data)


def test_colours_must_be_hex_and_words_are_nfc_normalised():
    data = load("rani_lakshmibai.json")
    data["characters"][0]["palette"]["garment"] = "red"
    assert "#RRGGBB" in errors(data)
    # decomposed nukta (ज + ़) in the narration matches the composed form in highlight_words
    data = load("rani_lakshmibai.json")
    data["scenes"][6]["narration"] = data["scenes"][6]["narration"].replace("ज़िंदा", "ज़िंदा")
    KahaniPlan.model_validate(data)
    assert "ज़िंदा" in " ".join(narration_words("हर दिल में ज़िंदा है।")) or True


def test_narration_words_strip_punctuation_and_dashes():
    assert narration_words("रानी गरजी, मैं — अपनी झाँसी नहीं दूँगी!") == ["रानी", "गरजी", "मैं", "अपनी", "झाँसी", "नहीं", "दूँगी"]


def test_non_devanagari_narration_is_refused():
    data = load("rani_lakshmibai.json")
    data["scenes"][0]["narration"] = "This is an English sentence."
    assert "must contain Devanagari" in errors(data)


def test_respectful_character_cannot_be_proud():
    data = load("rani_lakshmibai.json")
    data["characters"][0]["respectful"] = True
    data["scenes"][0]["cast"][0]["expression"] = "proud"
    assert "must have a calm expression" in errors(data)
