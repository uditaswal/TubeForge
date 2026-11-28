import hashlib
import json
from pathlib import Path

import pytest

from tubeforge.providers.content import kahani, youtube_skills

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "scripts"


def load(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def test_good_fixture_passes_schema_and_craft():
    plan, problems = kahani.validate_output(load("kahani_good"))
    assert plan is not None and problems == []
    assert plan.scenes[0].narration.split("?")[0].endswith("क्यों ली")


def test_greeting_and_missing_question_are_repairable_errors():
    plan, problems = kahani.validate_output(load("kahani_bad_greeting_no_question"))
    assert plan is not None
    text = " ".join(problems)
    assert "must open with a question" in text and "greeting" in text


def test_next_part_promise_needs_a_queued_next_part():
    _, problems = kahani.validate_output(load("kahani_bad_next_part_not_queued"))
    assert any("promises a next part" in p for p in problems)
    _, problems = kahani.validate_output(load("kahani_bad_next_part_not_queued"), next_part_queued=True)
    assert not any("promises a next part" in p for p in problems)


def test_every_scene_must_cite_a_supplied_source():
    data = load("kahani_good")
    data["scenes"][2]["source_ids"] = []
    _, problems = kahani.validate_output(data)
    assert any("scene 3 lists no source_ids" in p for p in problems)


def test_deity_must_be_marked_respectful():
    _, problems = kahani.validate_output(load("kahani_bad_deity_not_respectful"))
    assert any("set respectful true" in p for p in problems)
    data = load("kahani_bad_deity_not_respectful")
    data["characters"][-1]["respectful"] = True
    assert kahani.validate_output(data)[1] == []


def test_schema_errors_come_back_as_plain_lines_and_bad_json_is_reported():
    data = load("kahani_good")
    data["scenes"][1]["narration"] = "यह 1857 की बात है।"
    plan, problems = kahani.validate_output(data)
    assert plan is None and any("digits" in p for p in problems)
    plan, problems = kahani.validate_output("{not json")
    assert plan is None and "not valid JSON" in problems[0]


def test_long_sentences_ellipsis_and_unattributed_quotes_are_flagged():
    data = load("kahani_good")
    data["scenes"][1]["narration"] = "काशी की मनु झाँसी की महारानी बनी और तलवार घुड़सवारी तथा प्रजा का प्यार यही उसकी पहचान थी और यही उसकी शान भी थी हमेशा।"
    data["scenes"][2]["narration"] = data["scenes"][2]["narration"].replace("चल बसे।", "चल बसे...")
    data["scenes"][3]["narration"] = data["scenes"][3]["narration"].replace("गरजी, ", "गरजी, “").replace("दूँगी!", "दूँगी!”।")
    # fix highlight words/beats lost by the edits so only craft problems remain
    data["scenes"][1]["highlight_words"] = ["काशी", "तलवार", "घुड़सवारी"]
    data["scenes"][1]["beats"] = [{"at_word": "तलवार", "action": "raise_sword"}]
    data["sources"] = ["A standard retelling of the life of Rani Lakshmibai, reference work"]  # no attribution note
    _, problems = kahani.validate_output(data)
    text = " ".join(problems)
    assert "split it" in text and "ellipsis" in text and "traditionally attributed" in text


def test_exact_script_split_never_changes_words_and_balances_scenes():
    script = ("एक रानी ने पूरी अंग्रेज़ी फ़ौज से टक्कर क्यों ली? नाम था, लक्ष्मीबाई। काशी की मनु, झाँसी की महारानी बनी। "
              "फिर महाराज गंगाधर राव चल बसे। अंग्रेज़ों ने कहा, वारिस नहीं, तो झाँसी हमारी। रानी गरजी, मैं अपनी झाँसी नहीं दूँगी! "
              "रानी ने सैनिक जुटाए। अंग्रेज़ी फ़ौज ने किले को घेर लिया। वो वीरगति को प्राप्त हुईं। झाँसी की रानी आज भी ज़िंदा है।")
    groups = kahani.split_exact_script(script, 7)
    assert len(groups) == 7 and all(groups)
    assert " ".join(groups) == " ".join(script.split())
    with pytest.raises(ValueError, match="at least 7"):
        kahani.split_exact_script("एक। दो। तीन।", 7)
    with pytest.raises(ValueError, match="6-8 scenes"):
        kahani.split_exact_script(script, 3)


def test_enforce_exact_narration_discards_the_writers_words():
    good = load("kahani_good")
    script = " ".join(s["narration"] for s in good["scenes"])
    writer = json.loads(json.dumps(good, ensure_ascii=False))
    for scene in writer["scenes"]:
        scene["narration"] = "लेखक ने कुछ और लिखा है।"
    forced = kahani.enforce_exact_narration(writer, script)
    assert " ".join(s["narration"] for s in forced["scenes"]) == " ".join(script.split())
    # highlight words must still exist in the forced narration; the writer must be asked to repair if not
    plan, problems = kahani.validate_output(forced)
    assert plan is None or kahani.exact_script_kept(plan, script)
    if plan is None:
        assert any("highlight_words" in p or "at_word" in p for p in problems)


def test_profile_resource_set_is_opt_in_and_hash_pinned():
    legacy = youtube_skills.resource_set_for(youtube_skills.SKILL_TEMPLATE)
    kahani_set = youtube_skills.resource_set_for(kahani.PROFILE)
    assert "kahani-v1.md" not in legacy["yt-script"] and "kahani-v1.md" in kahani_set["yt-script"]
    _, h1 = youtube_skills.load_resources(template_version=youtube_skills.SKILL_TEMPLATE)
    _, h2 = youtube_skills.load_resources(template_version=kahani.PROFILE)
    assert set(h2) - set(h1) >= {"yt-script/kahani-v1.md"}
    body = (ROOT / ".agents/skills/yt-script/kahani-v1.md").read_bytes()
    assert h2["yt-script/kahani-v1.md"] == hashlib.sha256(body).hexdigest() and 0 < len(body) <= 40_000


def test_prompt_embeds_profile_schema_and_exact_script_without_a_model_call():
    prompt, hashes = kahani.build_prompt("रानी लक्ष्मीबाई की कहानी", ["Source A, a retelling"], exact_script="एक? दो।", series="वीरांगनाएँ", part=1)
    assert "RESOURCE yt-script/kahani-v1.md" in prompt and "KahaniPlan" in prompt and "EXACT_SCRIPT" in prompt
    assert "NEXT_PART_QUEUED false" in prompt and "SERIES वीरांगनाएँ PART 1" in prompt
    assert "yt-script/kahani-v1.md" in hashes
