"""T10 (producer part): a kahani plan renders to Day review files with fakes only: no model, no browser, no tokens."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from tests.test_batch_review_api import action, csrf, review, snapshot  # noqa: F401 (fixture import)
from tubeforge.db.models import TopicRecord
from tubeforge.db.repositories import Artifact
from tubeforge.domain.states import JobState
from tubeforge.pipeline import kahani_short
from tubeforge.rendering.kahani.schema import KahaniPlan

FIXTURE = Path(__file__).parent / "fixtures" / "scripts" / "kahani_good.json"
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")

SOURCES = [{"source_id": "s1", "url": "https://example.org/rani-lakshmibai", "title": "Rani Lakshmibai (reference retelling)",
            "excerpt": "Rani Lakshmibai of Jhansi led the defence of her fort in 1858 during the uprising against the East India Company."}]


def fake_tts(text: str, voice: str):
    """0.33 s of a soft two-tone per word at 24 kHz: deterministic, no model."""
    rate = 24000
    seconds = 0.33 * max(1, len(text.split()))
    t = np.arange(int(seconds * rate)) / rate
    return (0.25 * np.sin(2 * np.pi * 180 * t) + 0.12 * np.sin(2 * np.pi * 2400 * t) * np.sin(np.pi * t / seconds)).astype(np.float32), rate


def small_stub(render, silent):
    kahani_short.stub_renderer(render, silent)


def produce(tmp_path, **kw):
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    return plan, kahani_short.produce(plan, tmp_path / "short", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480, **kw)


def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,duration", "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_produce_writes_every_file_day_review_reads_and_the_audio_is_inside_qa(tmp_path):
    plan, out = produce(tmp_path)
    streams = {s["codec_type"]: s for s in probe(out.final)["streams"]}
    assert streams["video"]["width"] == 270 and streams["video"]["height"] == 480 and "audio" in streams
    assert abs(float(streams["video"]["duration"]) - out.report["duration_s"]) < 0.5
    assert 30 <= out.report["duration_s"] <= 61 and -15 <= out.report["lufs"] <= -13 and out.report["true_peak_db"] <= -1.5
    provenance = json.loads(out.audio_provenance.read_text(encoding="utf-8"))
    assets = {e["asset"] for e in provenance["audio_licenses"]}
    assert {"music", "voice"} <= assets and all(a.startswith("sfx:") for a in assets - {"music", "voice"})   # the default reel audio adds its licensed cues
    assert out.audio_provenance == out.final.parent / "reference" / "mix" / "audio-provenance.json"
    package = json.loads(out.content_package.read_text(encoding="utf-8"))
    assert [s["narration"] for s in package["script_sections"]] == [s.narration for s in plan.scenes]
    assert all(s["source_ids"] == ["s1"] for s in package["reference_short"]["scenes"]) and package["request"]["sources"] == SOURCES
    timeline = json.loads(out.timeline.read_text(encoding="utf-8"))
    assert timeline["alignment"]["method"] == "estimate" and timeline["alignment"]["fallback_reasons"]  # no aligner given: reason is recorded
    starts = [w["start"] for w in timeline["words"]]
    assert starts == sorted(starts) and len(timeline["scenes"]) == 7
    assert out.thumbnail.stat().st_size > 500 and (out.directory / "captions.html").read_text(encoding="utf-8").count('class="kcap"') == out.report["chunks"]
    stem, _ = __import__("soundfile").read(out.directory / "reference" / "mix" / "voice.wav", dtype="float32")
    assert float(np.max(np.abs(stem))) <= 0.76                                       # no clipped narration after the polish stage
    health = provenance["narration_health"]
    assert not [w for w in health["warnings"] if w["kind"] in {"clipping", "silence"}]
    assert (out.directory / "quality_report.json").is_file() and package["metadata"]["title_options"] and package["metadata"]["description"]
    assert not (out.directory / "silent.mp4").exists() and not (out.directory / "reference/mix/mix-raw.wav").exists()


def test_scenes_must_cite_supplied_sources_and_the_length_window_is_enforced(tmp_path):
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    with pytest.raises(kahani_short.KahaniError, match="not supplied"):
        kahani_short.produce(plan, tmp_path / "a", sources=[{**SOURCES[0], "source_id": "other"}], tts=fake_tts, renderer=small_stub)

    def silent_tts(text, voice):
        return np.zeros(100, dtype=np.float32), 24000

    with pytest.raises(kahani_short.KahaniError, match="almost no audio"):
        kahani_short.produce(plan, tmp_path / "b", sources=SOURCES, tts=silent_tts, renderer=small_stub)

    def slow_tts(text, voice):
        samples, rate = fake_tts(text, voice)
        return np.tile(samples, 3), rate

    with pytest.raises(kahani_short.KahaniError, match="must be 30-70 s"):
        kahani_short.produce(plan, tmp_path / "c", sources=SOURCES, tts=slow_tts, renderer=small_stub)


def test_cancellation_stops_before_any_render(tmp_path):
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    from tubeforge.rendering.shorts.encode import RenderCancelled
    with pytest.raises(RenderCancelled, match="cancelled"):
        kahani_short.produce(plan, tmp_path / "x", sources=SOURCES, tts=fake_tts, renderer=small_stub, cancelled=lambda: True)
    assert not (tmp_path / "x" / "final.mp4").exists()


def test_a_produced_short_lands_in_day_review_and_approval_stays_the_operators_click(review, tmp_path):  # noqa: F811
    client, runtime, repo, job_id, media = review
    _, out = produce(tmp_path)
    for name, stage, path in [("final", JobState.FINAL_RENDERING, out.final), ("content_package", JobState.CONTENT_GENERATING, out.content_package),
                              ("thumbnail", JobState.FINAL_RENDERING, out.thumbnail)]:
        runtime.artifacts.save(Artifact(job_id, stage, name, str(path), hashlib.sha256(path.read_bytes()).hexdigest(), {}))
    item = snapshot(client)
    assert item["preview_url"] and item["available"] and not item["qa_ok"]          # nothing approved, QA not yet recorded for these bytes
    assert "Kokoro" in json.dumps(item) or item["script"]["profile"] == "m6-content-kahani-v1"
    assert any(e["asset"] == "voice" for e in (item.get("disclosure") or {}).get("audio_licenses", [])) or item["script"]
    refused = action(client, "approve", item["reviewed_identity"])
    assert refused.status_code >= 400                                              # Approve is not possible without a QA record for the exact final
    with runtime.database.session_factory.begin() as session:
        row = session.get(TopicRecord, "batch-one")
        options = json.loads(row.options_json)
        options["batch_qa"] = {"exit_code": 0, "output": "stub QA PASS", "artifact_checksum": hashlib.sha256(out.final.read_bytes()).hexdigest()}
        row.options_json = json.dumps(options)
    csrf(client)
    item = snapshot(client)
    assert item["qa_ok"] and item["state"] == "needs_review"                        # still needs the operator's decision


def test_cancellation_during_synthesis_stops_before_next_line():
    from tubeforge.rendering.shorts.encode import RenderCancelled
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding='utf-8')))
    with pytest.raises(RenderCancelled, match='voice synthesis'):
        kahani_short.synthesize(plan, fake_tts, ffmpeg='ffmpeg', cancelled=lambda: True)


def test_review_package_is_deterministic_and_available_before_rendering():
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding='utf-8')))
    package = kahani_short.build_content_package(plan, SOURCES)
    assert package['kahani_plan'] == plan.model_dump(mode='json')
    assert package['request']['sources'] == SOURCES
    assert [section['narration'] for section in package['script_sections']] == [scene.narration for scene in plan.scenes]
    assert json.dumps(package, ensure_ascii=False, indent=2) == json.dumps(kahani_short.build_content_package(plan, SOURCES), ensure_ascii=False, indent=2)
