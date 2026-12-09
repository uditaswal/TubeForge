import pytest

from scripts.docu_captions_srt import Cue, read_ass, scene_cues, srt_document, validate


def test_ass_preserves_hindi_and_timestamps_and_ignores_cards():
    ass = r"""
Dialogue: 3,0:00:00.10,0:00:12.00,OverlayCalc,,0,0,0,,{\p1}m 0 0
Dialogue: 0,0:00:04.56,0:00:06.23,Caption,,0,0,0,,कुरुक्षेत्र, द्वारका
Dialogue: 0,0:00:01.23,0:00:04.56,Caption,,0,0,0,,{\an2}महाभारत\Nकब हुई?
"""
    assert srt_document(read_ass(ass), 6230) == (
        "1\n00:00:01,230 --> 00:00:04,560\nमहाभारत\nकब हुई?\n\n"
        "2\n00:00:04,560 --> 00:00:06,230\nकुरुक्षेत्र, द्वारका\n"
    )


def test_ass_wraps_spoken_text_without_changing_words_or_times():
    text = "युद्ध कब हुआ, इस प्रश्न पर इतिहासकारों ने कई जवाब दिए हैं।"
    cues = read_ass(f"Dialogue: 0,0:00:00.20,0:00:05.20,Caption,,0,0,0,,{text}")
    validate(cues, 5200)
    assert len(cues[0].lines) == 2
    assert " ".join(cues[0].lines) == text
    assert (cues[0].start, cues[0].end) == (200, 5200)


def test_scene_cues_keep_all_words_and_fit_video():
    text = "वाल्मीकि की रामायण में राम सेतु का वर्णन है। " * 7 + "आगे देखिए।"
    cues = scene_cues(text, 600, 17500)
    validate(cues, 18000)
    assert len(cues) > 2
    assert " ".join(line for cue in cues for line in cue.lines).split() == text.split()
    assert cues[0].start == 600
    assert cues[-1].end <= 17500


@pytest.mark.parametrize("cues", [
    [Cue(0, 1200, ("पहला",)), Cue(1199, 3000, ("दूसरा",))],
    [Cue(0, 999, ("पहला",))],
    [Cue(0, 6001, ("पहला",))],
    [Cue(0, 1000, ("क" * 43,))],
    [Cue(0, 1000, ("पहला", "दूसरा", "तीसरा"))],
    [Cue(6500, 7500, ("अंत",))],
])
def test_rejects_bad_cue_limits_and_order(cues):
    with pytest.raises(ValueError):
        srt_document(cues, 7000)
