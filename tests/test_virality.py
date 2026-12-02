"""Virality craft score: deterministic, advisory, Hindi-aware. Real script = the accepted Hanuman Sanjeevani Short (8 scenes)."""
import json

from tubeforge.providers.content import kahani, virality

HANUMAN = [
    "हनुमान जी ने जड़ी-बूटी लाने के बजाय पूरा पर्वत ही क्यों उठा लिया? इसका उत्तर लंका के युद्ध की उस रात में छिपा है।",
    "इंद्रजीत के ब्रह्मास्त्र से राम और लक्ष्मण रणभूमि में बेहोश पड़े थे। पूरी वानर सेना भी घायल थी।",
    "तब जाम्बवान ने कहा, हनुमान, तुम ही सबको बचा सकते हो। हिमालय जाकर चार दिव्य जड़ी-बूटियाँ ले आओ।",
    "हनुमान जी पवन की गति से उड़े। समुद्र, नदियाँ और नगर उनके नीचे से गुज़रते चले गए।",
    "लेकिन पर्वत पर पहुँचते ही औषधियाँ अदृश्य हो गईं। हनुमान जी उन्हें पहचान नहीं पाए।",
    "उन्हें क्रोध आया, और उन्होंने पर्वत का पूरा शिखर ही उखाड़ लिया। फिर वे आकाश में उड़ चले।",
    "औषधियों की गंध से राम, लक्ष्मण और सारे वानर ऐसे जागे, जैसे रात बीतने पर कोई सोकर उठता है।",
    "यानी जड़ी पहचान न पाने पर उन्होंने पूरा पर्वत ही ला दिया, और बाद में उसे वापस हिमालय पहुँचाया।",
]


def names(report):
    return {s.name: s for s in report.signals}


def test_the_accepted_hanuman_script_scores_well_but_misses_the_two_closing_asks():
    report = virality.score_narrations(HANUMAN)
    by = names(report)
    assert by["question hook"].met and by["short hook"].met and by["hook answered at the end"].met and by["a turn in the middle"].met
    assert by["question for the viewer"].points == 0 and by["follow invitation"].points == 0
    assert 55 <= report.total <= 85
    assert any("follow" in line for line in report.advice) and any("question to the viewer" in line for line in report.advice)


def test_adding_the_viewer_question_and_the_follow_line_completes_the_score():
    closing = HANUMAN[:-1] + [HANUMAN[-1] + " आप होते तो क्या करते, कमेंट में बताइए? रोज़ एक नई कहानी के लिए फॉलो करें।"]
    report = virality.score_narrations(closing)
    by = names(report)
    assert by["question for the viewer"].met and by["follow invitation"].met
    assert report.total > virality.score_narrations(HANUMAN).total + 25


def test_follow_without_a_daily_promise_earns_half_and_a_greeting_style_opening_loses_the_hook():
    half = virality.score_narrations(HANUMAN[:-1] + ["फॉलो करें।"])
    assert names(half)["follow invitation"].points == 7
    flat = virality.score_narrations(["नमस्कार दोस्तों आज हम एक कहानी सुनेंगे जो बहुत पुरानी है और सबने सुनी है।"] + HANUMAN[1:])
    assert names(flat)["question hook"].points == 0 and names(flat)["short hook"].points < 10


def test_empty_script_scores_zero_and_report_serialises():
    assert virality.score_narrations([]).total == 0
    data = virality.score_narrations(HANUMAN).as_dict()
    json.dumps(data, ensure_ascii=False)
    assert data["threshold"] == virality.THRESHOLD and len(data["signals"]) == 7 and sum(s["max"] for s in data["signals"]) == 100


def test_scoring_is_deterministic():
    assert virality.score_narrations(HANUMAN) == virality.score_narrations(list(HANUMAN))


def test_the_writer_prompt_carries_the_brief_and_the_existing_craft_rules_are_unchanged():
    prompt, _ = kahani.build_prompt("Sanjeevani", ["a source"])
    assert "VIRALITY CRAFT" in prompt and "follow for a daily kahani" in prompt
    assert "NEXT_PART_QUEUED" in prompt
