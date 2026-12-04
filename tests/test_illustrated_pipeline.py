"""Illustrated Cuts pipeline: routing, additivity of the registry, fakes-only end-to-end run at tiny size."""
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from tubeforge.media import audio_presets
from tubeforge.pipeline import registry
from tubeforge.rendering.illustrated.schema import IllustratedPlan

NARRATION = ["एक राजा ने अपने बच्चे नदी में बहते देखे, और कुछ नहीं बोला। क्यों?",
             "राजा ने गंगा को बस एक बार देखा, और सीधा सिम्प बन गए।",
             "गंगा बोलीं, शादी करूँगी, पर एक शर्त है। तुम सवाल नहीं पूछोगे।",
             "आठवें पर राजा से रहा नहीं गया। रुको! ये क्या कर रही हो?"]
CAPTIONS = [["Ek raja ne bache|nadi mein dekhe,", "Aur kuch nahi bola.|Kyun?"], ["Raja ne Ganga ko|ek baar dekha,", "aur ban gaye simp."],
            ["Ganga boli, shart hai,|sawal nahi poochna."], ["Aathve par ruk gaye.", "Ruko!|Ye kya kar rahi?"]]


def sample_plan() -> IllustratedPlan:
    scenes = [{"narration": n, "caption_lines": c, "image_prompt": f"scene {i} flat comic illustration, no text", "dramatic": i == 3}
              for i, (n, c) in enumerate(zip(NARRATION, CAPTIONS))]
    return IllustratedPlan.model_validate({"title": "Raja aur Ganga", "voice": "hm_omega", "scenes": scenes})


def fake_tts(text: str, voice: str):
    rng = np.random.default_rng(len(text))
    t = np.arange(int(24_000 * (0.8 + 0.02 * len(text)))) / 24_000
    return (0.25 * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * rng.random(len(t)))).astype(np.float32), 24_000


def test_registry_routes_and_stays_additive():
    assert registry.key_for(prompt_version=registry.ILLUSTRATED_PROMPT) == "illustrated"
    assert registry.key_for(prompt_version=registry.KAHANI_PROMPT) == "kahani"
    assert registry.key_for(prompt_version="m6-content-v8") == "story"
    assert registry.key_for(prompt_version=None) == "story"
    illustrated = registry.spec("illustrated")
    assert not illustrated.selectable and illustrated.status == "implemented"
    assert "illustrated" not in registry.batch_profiles()      # not offered anywhere until the Studio wiring lands
    assert len({p.key for p in registry.PIPELINES}) == len(registry.PIPELINES)


def test_unknown_preset_and_default_are_safe():
    assert audio_presets.get(None).id == "standard"
    with pytest.raises(KeyError):
        audio_presets.get("no-such-preset")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
@pytest.mark.parametrize("preset", [None, "mahabharat-epic"])
def test_end_to_end_with_fakes_tiny(tmp_path: Path, preset):
    from tubeforge.docu.images import PlaceholderProvider
    from tubeforge.pipeline import illustrated_short

    out = illustrated_short.produce(sample_plan(), tmp_path / "run", sources=[], tts=fake_tts, image_provider=PlaceholderProvider(),
                                    audio_preset=preset, width=144, height=256, fps=8, min_seconds=4.0, max_seconds=90.0)
    assert out.final.is_file() and out.final.stat().st_size > 1000
    assert out.report["audio_preset"] == (preset or "standard") and out.report["shots"] >= 4
    package = json.loads(out.content_package.read_text(encoding="utf-8"))
    assert package["visual_style"] == "illustrated-cuts" and package["audio_preset"] == (preset or "standard")
    assert package["profile"] == registry.ILLUSTRATED_PROMPT and len(package["script_sections"]) == 4
    provenance = json.loads(out.audio_provenance.read_text(encoding="utf-8"))
    assert provenance["audio_preset"] == (preset or "standard") and provenance["images"]["provider"] == "placeholder"
    assert -15.5 <= out.report["lufs"] <= -12.5 and out.report["true_peak_db"] <= -1.0
