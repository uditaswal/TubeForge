"""Tech Short producer: spec validation, timeline, art budget, bundle shape, measured checks, registry entry (no network, no browser)."""
import json
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from tubeforge.pipeline import registry
from tubeforge.pipeline import tech_short as ts

SPEC = Path(__file__).resolve().parents[1] / "config" / "tech-shorts" / "jwt-localstorage" / "spec.json"
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg needed")


def _clips(count, seconds=2.0, rate=24000):
    t = np.arange(int(seconds * rate)) / rate
    tone = (0.4 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return [(np.concatenate([np.zeros(2400, np.float32), tone, np.zeros(2400, np.float32)]), rate) for _ in range(count)]


def test_the_shipped_spec_is_valid_and_uses_chirp_not_gemini():
    spec = ts.load_spec(SPEC)
    assert "-Chirp3-HD-" in spec.data["voice"] and len(spec.data["art"]) <= ts.MAX_IMAGES
    assert 150 <= sum(len(x.split()) for x in spec.lines) <= 260   # 60-90 s at about 2.6 words/s


@pytest.mark.parametrize("change", [{"voice": "Algenib"}, {"voice": "gemini-3.1-flash-tts-preview"}, {"lines": ["one"]},
                                    {"art": {f"a{i}": "x" for i in range(ts.MAX_IMAGES + 1)}}, {"scenes": "missing.html"}])
def test_bad_specs_are_refused(tmp_path, change):
    data = json.loads(SPEC.read_text())
    data.update(change)
    for name in ("scenes.html", "thumb.html"):
        (tmp_path / name).write_text("<html></html>")
    (tmp_path / "spec.json").write_text(json.dumps(data))
    with pytest.raises(ts.TechShortError):
        ts.load_spec(tmp_path / "spec.json")


def test_timeline_follows_the_speech_and_scenes_tile_the_video():
    lines = ["Your token is easy to steal.", "It works, it survives a refresh, and it is one line.", "Where does yours live?", "Last line here now."]
    voice, rate, tl = ts.build_timeline(lines, _clips(len(lines)))
    assert len(tl["scenes"]) == 4 and tl["scenes"][0]["a"] == 0.0
    assert all(a["b"] > a["a"] for a in tl["scenes"]) and abs(tl["total"] - len(voice) / rate) < 0.05
    starts = [s["a"] for s in tl["scenes"]]
    assert starts == sorted(starts)
    assert len(tl["words"]) == sum(len(x.split()) for x in lines)
    assert all(w["e"] >= w["s"] for w in tl["words"]) and tl["words"][0]["s"] >= ts.LEAD
    assert tl["total"] == pytest.approx(tl["voice_end"] + ts.TAIL)


def test_synthesis_uses_the_chirp_call_with_the_spec_voice(tmp_path):
    calls = []

    class Fake:
        def synthesize_chirp(self, text, voice, language_code, speaking_rate):
            calls.append((voice, language_code, speaking_rate))
            path = tmp_path / "x.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(b"\x10\x00" * 2400)
            return type("S", (), {"audio": path.read_bytes()})()

    spec = ts.load_spec(SPEC)
    clips = ts.synthesize(spec, tmp_path, client=Fake())
    assert len(clips) == len(spec.lines) and {c[0] for c in calls} == {spec.data["voice"]} and {c[1] for c in calls} == {"en-US"}


def test_art_is_drawn_once_each_and_existing_pictures_are_not_redrawn(tmp_path):
    drawn = []

    class Provider:
        last_reused = False

        def get(self, request, folder):
            drawn.append(request.id)
            assert "No text" in request.prompt
            from PIL import Image
            Image.new("RGB", (8, 8)).save(folder / request.filename)
            return folder / request.filename

    spec = ts.load_spec(SPEC)
    assert set(ts.draw_art(spec, tmp_path, provider=Provider()).values()) == {"drawn"}
    assert set(ts.draw_art(spec, tmp_path, provider=Provider()).values()) == {"exists"}
    assert drawn == list(spec.data["art"])


def _tiny_video(path, seconds=2, size="64x64"):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=navy:s={size}:d={seconds}", "-f", "lavfi", "-i", f"sine=f=300:d={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)


def test_checks_fail_a_wrong_size_and_report_each_measurement(tmp_path):
    _tiny_video(tmp_path / "final.mp4")
    spec = ts.load_spec(SPEC)
    qa = ts.check_final(tmp_path / "final.mp4", spec, {"voice_end": 80.0})
    status = {c["check"]: c["status"] for c in qa["checks"]}
    assert qa["status"] == "FAIL" and status["size"] == "FAIL" and status["duration"] == "FAIL" and status["decode"] == "PASS"
    assert set(status) == {"size", "duration", "audio", "loudness", "speaking rate", "decode"}


def test_bundle_is_a_complete_reference_bundle_and_the_manifest_points_at_it(tmp_path):
    from tubeforge.reference import manual_import
    _tiny_video(tmp_path / "final.mp4", seconds=12)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=1", "-frames:v", "1", str(tmp_path / "thumbnail.png")], check=True)
    (tmp_path / "timeline.json").write_text(json.dumps({"total": 12}))
    spec = ts.load_spec(SPEC)
    bundle = ts.write_bundle(spec, tmp_path)
    assert manual_import._is_bundle(bundle)
    script = json.loads((bundle / "script.json").read_text())
    assert script["voice"]["model"] == "chirp3-hd" and script["narration"] == spec.lines
    qa = {"loudness": {"input_i": "-14.0", "input_tp": "-2.0"}, "video": {"duration": 83.4}, "status": "PASS"}
    manifest = json.loads(ts.write_manifest(spec, tmp_path, qa).read_text())
    assert manifest["videos"][0]["path"] == str(bundle.resolve()) and manifest["videos"][0]["language"] == "en"
    assert "Unpublished" in manifest["videos"][0]["notes"]


def test_registry_lists_it_as_a_cli_pipeline_on_the_shared_spine():
    tech = registry.spec("tech")
    assert tech.status == "cli only" and not tech.selectable and tech.batch_profile is None
    assert {"voice", "mix", "master", "finish"} <= set(tech.shared_stages)
    assert "tech" not in registry.batch_profiles()


def test_header_brand_and_topic_are_editable_and_no_idea_source_on_screen(tmp_path):
    from tubeforge.rendering.tech import frames
    spec = ts.load_spec(Path("config/tech-shorts/jwt-localstorage/spec.json"))
    assert (spec.data["brand"], spec.data["topic"]) == ("ProtoTech", "Web Security")
    page = frames.stage_page(spec.folder / spec.data["scenes"], tmp_path, "scenes.html", {"BRAND": "ProtoTech", "TOPIC": "System <Design>"})
    text = page.read_text(encoding="utf-8")
    assert "ProtoTech · System &lt;Design&gt;" in text
    assert "{{" not in text and "TUBEFORGE" not in text and "Idea source" not in text


def test_brand_and_topic_are_validated(tmp_path):
    data = json.loads(Path("config/tech-shorts/jwt-localstorage/spec.json").read_text(encoding="utf-8"))
    data["topic"] = "x" * 40
    folder = tmp_path / "s"
    shutil.copytree("config/tech-shorts/jwt-localstorage", folder)
    (folder / "spec.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ts.TechShortError):
        ts.load_spec(folder / "spec.json")


def test_topic_is_inferred_and_credit_is_stripped():
    assert ts.infer_topic("Stop Storing JWTs in localStorage", ["attackers steal the token"]) == "Web Security"
    assert ts.infer_topic("How a load balancer scales", ["cache and shard the database"]) == "System Design"
    assert ts.infer_topic("Hello", ["nothing relevant"]) == "Tech"
    text = ts.strip_credit('Great tip.\n\nIdea source: "X" by Someone, https://youtu.be/x. Original summary.\n\nMusic: Pixabay.\n')
    assert "Idea source" not in text and "Music: Pixabay." in text


def test_brand_setting_is_a_validated_text_setting():
    from tubeforge.core import runtime_settings as rs
    definition = rs.BY_KEY["tech_short.brand"]
    assert rs._coerce(definition, "  ProtoTech  ") == "ProtoTech"
    with pytest.raises(rs.SettingError):
        rs._coerce(definition, "x" * 25)
