import numpy as np
import pytest

from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.rendering.kahani import alignment as al

LINES = [
    al.LineSpan("झाँसी के किले पर, घोड़े की टापों के साथ आई एक रानी।", 0.5, 4.5, 1),
    al.LineSpan("नाम था, लक्ष्मीबाई।", 5.0, 6.8, 1),
]


class Fake:
    """Aligner that returns evenly spaced words inside the clip it is given."""

    def __init__(self, drop=0, fail=False, zero=False):
        self.drop, self.fail, self.zero, self.calls = drop, fail, zero, 0

    def align(self, audio, text):
        self.calls += 1
        if self.fail:
            raise RuntimeError("model exploded")
        words = text.split()[: len(text.split()) - self.drop]
        span = len(audio) / al.SAMPLE_RATE
        step = span / max(len(words), 1)
        return [(w, i * step, i * step + (0 if self.zero else step * 0.9)) for i, w in enumerate(words)]


def silence(seconds=8.0):
    return np.zeros(int(seconds * al.SAMPLE_RATE), dtype=np.float32)


def test_estimate_covers_the_span_in_order_and_pauses_weigh_more():
    words = al.estimate_words("नाम था, लक्ष्मीबाई।", 5.0, 6.8)
    assert [w.word for w in words] == ["नाम", "था,", "लक्ष्मीबाई।"]
    assert words[0].start == 5.0 and words[-1].end == 1.8 + 5.0
    assert all(a.end == b.start for a, b in zip(words, words[1:]))
    assert all(w.source == "estimate" for w in words)
    with pytest.raises(ValueError):
        al.estimate_words("", 0, 1)


def test_successful_alignment_uses_the_model_times_inside_each_line():
    result = al.align_lines(None, LINES, aligner=Fake(), audio_16k=silence(), model_name="small")
    assert result.method == "whisper-forced" and result.fallback_reasons == () and result.model == "small"
    assert len(result.words) == 12 + 3
    first = [w for w in result.words if w.start < 4.6]
    assert first[0].start >= 0.5 and first[-1].end <= 4.5
    assert all(w.source == "whisper" for w in result.words)
    assert all(b.start >= a.end - 1e-6 for a, b in zip(result.words, result.words[1:]))


@pytest.mark.parametrize("fake,needle", [(Fake(fail=True), "aligner_error"), (Fake(drop=1), "word_count_mismatch"), (Fake(zero=True), "non_monotonic_or_zero_length")])
def test_any_trouble_falls_back_to_the_estimate_with_a_logged_reason(fake, needle):
    logged = []
    result = al.align_lines(None, LINES, aligner=fake, audio_16k=silence(), log=logged.append)
    assert result.method == "estimate" and len(result.words) == 15
    assert all(needle in reason for reason in result.fallback_reasons) and len(result.fallback_reasons) == 2
    assert logged == list(result.fallback_reasons)


def test_one_bad_line_does_not_spoil_the_rest():
    class FirstFails(Fake):
        def align(self, audio, text):
            if text.startswith("झाँसी"):
                raise RuntimeError("boom")
            return super().align(audio, text)

    result = al.align_lines(None, LINES, aligner=FirstFails(), audio_16k=silence())
    assert result.method == "mixed"
    assert {w.source for w in result.words[:12]} == {"estimate"} and {w.source for w in result.words[12:]} == {"whisper"}
    assert len(result.fallback_reasons) == 1


def test_time_budget_runs_out_and_the_rest_is_estimated():
    result = al.align_lines(None, LINES, aligner=Fake(), audio_16k=silence(), budget_seconds=-1)
    assert result.method == "estimate" and all("time_budget_exceeded" in r for r in result.fallback_reasons)


def test_no_aligner_means_estimate_and_cancellation_is_not_swallowed():
    assert al.align_lines(None, LINES, aligner=None).method == "estimate"
    with pytest.raises(RuntimeError, match="cancelled"):
        al.align_lines(None, LINES, aligner=Fake(), audio_16k=silence(), cancelled=lambda: True)


def test_settings_override_reaches_the_alignment_options(tmp_path, monkeypatch):
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"))
    store = runtime_settings.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(runtime_settings, "shared", lambda: store)
    assert al.configured_options() == ("small", 2, 600)
    store.update("kahani.alignment_medium_model", True, "test", settings)
    store.update("kahani.alignment_threads", 4, "test", settings)
    store.update("kahani.alignment_timeout_seconds", 120, "test", settings)
    assert al.configured_options() == ("medium", 4, 120)
    for key in ("kahani.alignment_medium_model", "kahani.alignment_threads", "kahani.alignment_timeout_seconds"):
        definition = runtime_settings.BY_KEY[key]
        assert definition.help and definition.group == "Kahani Shorts"
    with pytest.raises(runtime_settings.SettingError):
        store.update("kahani.alignment_threads", 9, "test", settings)


def test_cancelled_alignment_stops_even_when_no_aligner_is_available():
    from tubeforge.rendering.kahani.alignment import LineSpan, align_lines
    from tubeforge.rendering.shorts.encode import RenderCancelled
    with pytest.raises(RenderCancelled, match='alignment cancelled'):
        align_lines(None, [LineSpan('नमस्ते दुनिया', 0.0, 1.0)], aligner=None, cancelled=lambda: True)


# --- words the aligner splits (hyphenated Hindi words) ------------------------------------------------------------------

def test_tokens_are_regrouped_onto_the_script_words():
    words = ["हनुमान", "जी", "ने", "जड़ी-बूटी", "लाने", "के"]
    split = [("हनुमान", 0.0, 0.5), ("जी", 0.5, 0.6), ("ने", 0.6, 0.7), ("जड़ी", 0.7, 0.9), ("बूटी", 0.9, 1.2), ("लाने", 1.2, 1.5), ("के", 1.5, 1.6)]
    merged = al.regroup_tokens(split, words)
    assert [w for w, _, _ in merged] == words and merged[3][1:] == (0.7, 1.2)                      # one word, from the first start to the last end
    assert al.regroup_tokens(split[:3] + [("जड़ी-बूटी", 0.7, 1.2)] + split[5:], words) == split[:3] + [("जड़ी-बूटी", 0.7, 1.2)] + split[5:]   # already one token each
    triple = [("हनुमान", 0, 1), ("जड़", 1, 1.2), ("ी", 1.2, 1.3), ("बूटी", 1.3, 1.6)]
    assert [w for w, _, _ in al.regroup_tokens(triple, ["हनुमान", "जड़ी-बूटी"])] == ["हनुमान", "जड़ी-बूटी"]
    assert al.regroup_tokens([("कुछ", 0, 1), ("और", 1, 2), ("शब्द", 2, 3)], ["हनुमान", "जी"]) is None      # text that does not match is never forced


def test_a_line_with_a_hyphenated_word_is_aligned_not_estimated():
    text = "हनुमान जी ने जड़ी-बूटी लाने के बजाय पूरा पर्वत ही क्यों उठा लिया?"

    class Splitting:
        def align(self, audio, line):
            pieces = []
            for word in line.split():
                pieces += [p for part in word.split("-") for p in (part,)]
            span = len(audio) / al.SAMPLE_RATE
            step = span / len(pieces)
            return [(p, i * step, i * step + step * 0.9) for i, p in enumerate(pieces)]
    result = al.align_lines(None, [al.LineSpan(text, 0.5, 7.0, 0)], aligner=Splitting(), audio_16k=silence(8.0))
    assert not result.fallback_reasons and {w.source for w in result.words} == {"whisper"} and len(result.words) == len(text.split())
    plain = al.align_lines(None, [al.LineSpan(text, 0.5, 7.0, 0)], aligner=Fake(drop=1), audio_16k=silence(8.0))
    assert plain.fallback_reasons and {w.source for w in plain.words} == {"estimate"}                 # a genuinely wrong count still falls back
