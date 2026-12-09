"""Focused checks for the standalone voice-research harness."""
import pytest

from tubeforge.media.hindi_pronunciation import OVERRIDES, hindi_phonemes, spoken_hindi


class Tokenizer:
    def __init__(self):
        self.vocab = set("".join(OVERRIDES.values()))

    def phonemize(self, text, *, lang):
        assert lang == "hi"
        return " ".join(text.replace("यही", "jəhiː").split())


def test_phoneme_overrides_preserve_surrounding_clause_and_punctuation():
    assert hindi_phonemes(Tokenizer(), "ये आठ वसु") == f"ये {OVERRIDES['आठ']} वसु"
    assert hindi_phonemes(Tokenizer(), "आठवें पर आठवाँ") == f"{OVERRIDES['आठवें']} पर {OVERRIDES['आठवाँ']}"
    assert hindi_phonemes(Tokenizer(), "पहले आठवां") == "पहले आठवां"


def test_phoneme_override_requires_entire_tokenizer_vocabulary():
    tokenizer = Tokenizer()
    tokenizer.vocab.remove("ʈ")
    with pytest.raises(ValueError, match="Unsupported Hindi phonemes.*ʈ"):
        hindi_phonemes(tokenizer, "ये आठ वसु")


def test_loanword_substitutions_preserve_existing_spoken_copy_and_boundaries():
    text = "Simp बना, part two में। पार्ट टू में। simple बना।"
    spoken = spoken_hindi(text)
    assert spoken == "सिम्प बना, पार्ट तू में। पार्ट तू में। simple बना।"


@pytest.mark.parametrize("enabled", [False, True])
def test_kahani_producer_routes_hindi_profile_without_changing_script(enabled, tmp_path, monkeypatch):
    from contextlib import nullcontext

    import numpy as np

    from tubeforge.core.config import KokoroProviderConfig
    from tubeforge.media import hindi_pronunciation, voice
    from tubeforge.pipeline import kahani_local, kahani_short

    calls = []
    accepted = "ये आठ वसु, part two।"

    class Engine:
        tokenizer = Tokenizer()

        def create(self, text, **options):
            calls.append((text, options))
            return np.ones(480, dtype=np.float32), 24_000

    monkeypatch.setattr(voice, "engine", lambda *args: Engine())
    monkeypatch.setattr(kahani_local.alignment, "WhisperLineAligner", lambda *a, **k: object())
    monkeypatch.setattr(kahani_local.hyperframes_renderer, "HyperFramesRenderer", lambda **kwargs: object())
    monkeypatch.setattr(kahani_local, "browser_environment", lambda: nullcontext({}))
    from tubeforge.rendering.cutout import choose

    monkeypatch.setattr(choose, "library_for", lambda plan: None)   # the plan here is plain text; cast art is irrelevant to the voice route

    def produce(plan, folder, *, tts, voice_profile, **kwargs):
        assert plan == accepted
        samples, rate = tts(plan, "hm_omega")
        assert rate == 24_000
        assert voice_profile == (hindi_pronunciation.PROFILE if enabled else None)
        expected_gap = round(0.14 * rate)
        if enabled:
            assert len(samples) == 960 + expected_gap
            assert not samples[480:480 + expected_gap].any()
        else:
            assert len(samples) == 480

    monkeypatch.setattr(kahani_short, "produce", produce)
    cfg = KokoroProviderConfig(
        model_path=tmp_path / "model.onnx",
        voices_path=tmp_path / "voices.bin",
        **({"kahani_hindi_pronunciation": True} if enabled else {}),
    )
    producer = kahani_local.KahaniLocalProducer(cfg, None, ffmpeg="ffmpeg")
    monkeypatch.setattr(producer, "preflight", lambda: (tmp_path, 2, 600, "hyperframes", "node-path"))
    producer(accepted, [], tmp_path, lambda: False, voice_source="local")
    from tubeforge.media import delivery

    options = {"voice": "hm_omega", "speed": delivery.current().voice_speed, "lang": "hi"}
    if enabled:
        options["is_phonemes"] = True
        assert calls == [(f"ये {OVERRIDES['आठ']} वसु", options), ("पार्ट तू।", options)]
    else:
        assert calls == [(accepted, options)]
