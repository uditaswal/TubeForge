import json
from pathlib import Path

import pytest

from tubeforge.rendering.kahani import captions

FIXTURES = Path(__file__).parent / "fixtures" / "kahani"


def test_chunking_reproduces_the_reels_own_chunks_from_its_timeline():
    timeline = json.loads((FIXTURES / "rani_timeline.json").read_text(encoding="utf-8"))
    expected = json.loads((FIXTURES / "rani_chunks.json").read_text(encoding="utf-8"))  # produced by the original TS algorithm
    chunks = captions.build_chunks(captions.words_from_timeline(timeline))
    assert len(chunks) == len(expected) == 41
    for got, want in zip(chunks, expected):
        assert [w.word for w in got.words] == want["words"]
        assert [w.hl for w in got.words] == want["hl"]
        assert got.start == pytest.approx(want["start"]) and got.end == pytest.approx(want["end"])


def test_every_chunk_is_one_to_four_words_and_within_a_scene():
    timeline = json.loads((FIXTURES / "rani_timeline.json").read_text(encoding="utf-8"))
    for chunk in captions.build_chunks(captions.words_from_timeline(timeline)):
        assert 1 <= len(chunk.words) <= captions.MAX_WORDS
        assert len({w.scene for w in chunk.words}) == 1


def test_rules_gap_scene_change_punctuation_and_length():
    w = lambda text, s, e, scene=1: captions.CaptionWord(text, s, e, False, scene)  # noqa: E731
    gap = captions.build_chunks([w("एक", 0, 0.3), w("दो", 1.0, 1.3)])
    assert [len(c.words) for c in gap] == [1, 1]
    scene = captions.build_chunks([w("एक", 0, 0.3), w("दो", 0.31, 0.6, 2)])
    assert [len(c.words) for c in scene] == [1, 1]
    punct = captions.build_chunks([w("एक", 0, 0.3), w("दो,", 0.31, 0.6), w("तीन", 0.61, 0.9)])
    assert [len(c.words) for c in punct] == [2, 1]
    one = captions.build_chunks([w("नाम,", 0, 0.3), w("था", 0.31, 0.6)])  # a lone punctuated word does not flush at 1 word
    assert [len(c.words) for c in one] == [2]
    long = captions.build_chunks([w("लक्ष्मीबाई", 0, 0.3), w("महारानी", 0.31, 0.6), w("झाँसी", 0.61, 0.9)])
    assert [len(c.words) for c in long] == [3]  # 18 chars after two words, 24 after the third: the word that crosses 22 closes the chunk


def test_displayed_word_strips_trailing_commas_dandas_and_dashes_but_keeps_question_marks():
    assert captions.CaptionWord("किले,", 0, 1).shown == "किले"
    assert captions.CaptionWord("लक्ष्मीबाई।", 0, 1).shown == "लक्ष्मीबाई"
    assert captions.CaptionWord("क्या?", 0, 1).shown == "क्या?"
    assert captions.CaptionWord("दूँगी!", 0, 1).shown == "दूँगी!"


def test_windows_bridge_near_chunks_and_trail_after_the_last():
    w = lambda text, s, e: captions.CaptionWord(text, s, e, False, 1)  # noqa: E731
    chunks = [captions.Chunk((w("एक", 0.0, 0.5),)), captions.Chunk((w("दो", 0.6, 1.0),)), captions.Chunk((w("तीन", 2.0, 2.4),))]
    spans = captions.windows(chunks)
    assert spans[0] == pytest.approx((-0.04, 0.56))     # next starts 0.1 s after: held until 0.04 s before it
    assert spans[1] == pytest.approx((0.56, 1.28))      # next starts 1.0 s after: 0.28 s tail
    assert spans[2] == pytest.approx((1.96, 2.68))
    assert captions.chunk_at(chunks, 0.3) == 0 and captions.chunk_at(chunks, 1.5) is None


def test_html_has_no_letter_spacing_and_marks_gold_words_with_timing():
    timeline = json.loads((FIXTURES / "rani_timeline.json").read_text(encoding="utf-8"))
    chunks = captions.build_chunks(captions.words_from_timeline(timeline))
    markup = captions.caption_track_html(chunks)
    assert "letter-spacing" not in markup.lower() and "letter-spacing" not in captions.CAPTION_CSS.lower()
    assert markup.count('class="kcap"') == 41 and 'class="kcap-w hl"' in markup and 'data-duration="' in markup
    assert captions.GOLD == "#FFC93C" and captions.BLOCK_MAX_WIDTH <= 940


def test_bundled_fonts_and_licence_exist():
    for name in list(captions.FONT_FILES.values()) + ["NotoSansDevanagari-OFL.txt"]:
        assert (captions.FONT_DIR / name).stat().st_size > 1000
