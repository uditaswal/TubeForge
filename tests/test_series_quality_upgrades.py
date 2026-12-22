"""Tests for anti-slop quality upgrades, hybrid Veo/Flow clips, overlays, continuity guard, and unified video CLI."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from scripts.cleanup_backups import move_backups
from scripts.series.episode_spec import load_episode
from scripts.series.make_stills import BIBLE, check_continuity, reference_images_for
from scripts.series.make_video import build_caption_events, build_filter, build_overlay_events, build_shots
from scripts.video_cli import audit_video, main as video_cli_main, scaffold_episode, validate_episode
from tubeforge.reference.manual_import import Entry, build_bundle


def _write_test_episode(tmp_path: Path, *, with_palace_oar: bool = False, with_clip: bool = False) -> Path:
    ep_dir = tmp_path / "ep99"
    (ep_dir / "stills").mkdir(parents=True)
    (ep_dir / "clips").mkdir(parents=True)
    Image.new("RGB", (540, 960), (45, 25, 65)).save(ep_dir / "stills" / "s1.png")
    Image.new("RGB", (540, 960), (95, 55, 25)).save(ep_dir / "stills" / "s2.png")
    still_1 = {
        "id": "s1",
        "lines": [0],
        "prompt": "{bhishma} and {satyavati} in a palace courtyard" if with_palace_oar else "{bhishma} and {satyavati_queen} in a palace courtyard",
    }
    if with_clip:
        clip_path = ep_dir / "clips" / "s1.mp4"
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=540x960:rate=30:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip_path)],
            check=True,
        )
        still_1["video_clip"] = "clips/s1.mp4"
    spec = {
        "series": "mahabharata",
        "episode": 99,
        "title": "परीक्षण अध्याय",
        "source": "Ganguli Adi Parva Sec. 104",
        "thumbnail": {"headline_devanagari": "पुराना नियम", "headline_roman": "Purana Niyam", "still_id": "s1"},
        "lines": ["भीष्म ने सत्य नहीं छोड़ा।", "सत्यवती ने उपाय बताया।"],
        "captions": [["Bhishm ne satya|nahi chhoda."], ["Satyavati ne|upay bataya."]],
        "stills": [still_1, {"id": "s2", "lines": [1], "prompt": "{satyavati_queen} speaking calmly in a royal hall"}],
        "overlays": [
            {"line": 0, "kind": "citation", "title": "ADI PARVA · SEC. 104", "subtitle": "Sambhava Parva"},
            {"line": 1, "kind": "term_card", "title": "NIYOGA", "subtitle": "Vedic succession custom"},
        ],
        "voice_directions": [
            {"line": 0, "style": "solemn storyteller", "rate": 0.95, "pause_after_s": 0.6},
            {"line": 1, "style": "warm reveal", "rate": 1.0, "pause_after_s": 0.4},
        ],
        "music": {"bed": {"licensed": "nu-flute"}, "climax": {"licensed": "big-drumming"}, "end_theme": {"licensed": "the-curtain-rises"}},
        "cues": [{"line": 0, "kind": "silence"}, {"line": 1, "kind": "riser"}],
    }
    (ep_dir / "episode.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return ep_dir


def test_continuity_guard_flags_oar_in_palace_and_passes_queen_variant(tmp_path):
    bible = json.loads(BIBLE.read_text(encoding="utf-8"))
    bad_ep = _write_test_episode(tmp_path / "bad", with_palace_oar=True)
    rep_bad = validate_episode(bad_ep, strict_continuity=True)
    assert not rep_bad["ok"]
    assert any(issue["rule_id"] == "no-oar-in-palace" for issue in rep_bad["continuity"])

    good_ep = _write_test_episode(tmp_path / "good", with_palace_oar=False)
    rep_good = validate_episode(good_ep, strict_continuity=True)
    assert rep_good["ok"]
    assert rep_good["continuity"] == []

    # Character reference sheet resolution
    ref_dir = tmp_path / "chars"
    ref_dir.mkdir()
    Image.new("RGB", (64, 64), (10, 20, 30)).save(ref_dir / "bhishma.png")
    bible_custom = {**bible, "reference_images_dir": str(ref_dir)}
    refs = reference_images_for({"prompt": "{bhishma} and {satyavati_queen}"}, bible_custom, root=tmp_path)
    assert list(refs) == ["bhishma"]


def test_spec_rejects_unsafe_video_clip_and_invalid_overlay(tmp_path):
    ep_dir = _write_test_episode(tmp_path)
    spec_path = ep_dir / "episode.json"
    data = json.loads(spec_path.read_text(encoding="utf-8"))

    bad_clip = json.loads(json.dumps(data))
    bad_clip["stills"][0]["video_clip"] = "../escape.mp4"
    spec_path.write_text(json.dumps(bad_clip), encoding="utf-8")
    with pytest.raises(ValueError, match="safe relative path"):
        load_episode(ep_dir, allow_invalid_licensed=True)

    bad_ov = json.loads(json.dumps(data))
    bad_ov["overlays"] = [{"line": 0, "kind": "unknown", "title": "X"}]
    spec_path.write_text(json.dumps(bad_ov), encoding="utf-8")
    with pytest.raises(ValueError, match="overlay needs valid"):
        load_episode(ep_dir, allow_invalid_licensed=True)


def test_hybrid_clip_plus_still_overlay_render_and_qa_and_clean_cover(tmp_path):
    ep_dir = _write_test_episode(tmp_path, with_clip=True)
    ep = load_episode(ep_dir, allow_invalid_licensed=True)
    starts, duration = [0.0, 2.5], 5.0
    shots = build_shots(ep.data["stills"], starts, duration, target=2.5)
    assert shots[0]["video_clip"] == "clips/s1.mp4"
    assert "video_clip" not in shots[1]
    events = build_caption_events(ep.data["captions"], starts, duration)
    overlays = build_overlay_events(ep.data["overlays"], starts, duration)
    graph = build_filter(shots, events, living=False, clips=False, overlays=overlays, fps=30)
    assert "drawbox=" in graph and "ADI PARVA" in graph and "NIYOGA" in graph

    # Render a real 5s 1080x1920 30fps MP4 with 48kHz stereo AAC audio calibrated to ~-14 LUFS
    graph_file = ep_dir / "filter.txt"
    graph_file.write_text(graph, encoding="utf-8")
    silent = ep_dir / "silent.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-v", "error", "-y",
            "-stream_loop", "-1", "-i", str(ep_dir / "clips" / "s1.mp4"),
            "-loop", "1", "-t", "3.0", "-i", str(ep_dir / "stills" / "s2.png"),
            "-filter_complex_script", str(graph_file), "-map", "[vout]", "-an",
            "-t", "5.0", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(silent),
        ],
        check=True,
    )
    final_mp4 = ep_dir / "final.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-v", "error", "-y",
            "-i", str(silent), "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5",
            "-af", "volume=-11dB,aformat=channel_layouts=stereo",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
            "-shortest", str(final_mp4),
        ],
        check=True,
    )

    qa = audit_video(ep_dir, contact_out=ep_dir / "qa" / "contact_audit.png")
    assert qa["gates"]["resolution"]["status"] == "PASS"
    assert qa["gates"]["frame_rate"]["status"] == "PASS"
    assert qa["gates"]["audio_spec"]["status"] == "PASS"
    assert qa["gates"]["anomalies"]["status"] == "PASS"
    assert (ep_dir / "qa" / "contact_audit.png").is_file()

    # Verify clean caption-free cover_file support in manual_import.build_bundle
    clean_cover = ep_dir / "stills" / "s2.png"
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    entry = Entry(path=final_mp4, title="Hybrid Test", cover_file=clean_cover)
    build_bundle(entry, bundle_dir)
    assert (bundle_dir / "cover.jpg").is_file()
    with Image.open(bundle_dir / "cover.jpg") as img:
        # Clean cover s2.png is warm brown (95, 55, 25), not the blue testsrc2 video frame
        r, g, b = img.getpixel((img.width // 2, img.height // 2))
        assert r > b + 30


def test_video_cli_scaffold_validate_and_backup_cleanup(tmp_path):
    out = tmp_path / "ep11"
    spec = scaffold_episode("mahabharata", 11, "सत्यवती का रहस्य", "Ganguli Adi Parva CV", out)
    assert spec.is_file()
    # Spec-only validation passes with --allow-invalid-music, reports render_ready=False, and --require-assets fails cleanly
    rep = validate_episode(out, strict_continuity=True, allow_invalid_music=True)
    assert rep["ok"] and not rep["render_ready"]
    assert video_cli_main(["validate", str(out), "--strict-continuity", "--require-assets", "--allow-invalid-music", "--json"]) == 1

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    bak = data_dir / "tubeforge.db.bak-20261221"
    bak.write_text("backup", encoding="utf-8")
    assert len(move_backups(data_dir, apply=False)) == 1
    assert bak.is_file()
    assert len(move_backups(data_dir, apply=True)) == 1
    assert not bak.exists()
    assert (data_dir / "backups" / bak.name).is_file()


def test_short_clip_rejection_symlink_escape_and_packaged_cli_import(tmp_path):
    import os
    import sys
    from scripts.series.make_video import validate_clip_durations

    ep_dir = _write_test_episode(tmp_path, with_clip=True)
    shots = [{"t": 0.0, "dur": 5.0, "still": "s1", "crop": (0, 0, 1), "beat_start": True, "video_clip": "clips/s1.mp4"}]
    # 2s clip for 5s beat must fail closed by default, and allow looping when opted in
    with pytest.raises(ValueError, match="shorter than narration beat"):
        validate_clip_durations(shots, ep_dir, allow_short_clips=False)
    loop_map = validate_clip_durations(shots, ep_dir, allow_short_clips=True)
    assert loop_map == {0: True}

    # Symlink escaping episode directory must be rejected by episode_spec
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"fake")
    escape_link = ep_dir / "clips" / "escape.mp4"
    escape_link.symlink_to(outside)
    spec_path = ep_dir / "episode.json"
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    data["stills"][0]["video_clip"] = "clips/escape.mp4"
    spec_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="symlink resolves outside"):
        load_episode(ep_dir, allow_invalid_licensed=True)

    # Simulate a genuine installed wheel (ONLY tubeforge/{__init__,cli,video_cli}.py in site-packages, no scripts/ anywhere in parents)
    import shutil
    repo_pkg = Path(__file__).resolve().parents[1] / "src" / "tubeforge"
    fake_site = tmp_path / "wheel-site"
    fake_pkg = fake_site / "tubeforge"
    fake_pkg.mkdir(parents=True)
    for mod in ("__init__.py", "cli.py", "video_cli.py"):
        shutil.copy2(repo_pkg / mod, fake_pkg / mod)
    iso_dir = tmp_path / "isolated-cwd"
    iso_dir.mkdir()
    env_wheel = {**os.environ, "PYTHONPATH": str(fake_site)}
    p_help = subprocess.run([sys.executable, "-m", "tubeforge.cli", "video", "--help"], cwd=str(iso_dir), env=env_wheel, capture_output=True, text=True)
    assert p_help.returncode == 0 and "scaffold" in p_help.stdout and "qa" in p_help.stdout

    sc_out = iso_dir / "ep_iso"
    p_sc = subprocess.run(
        [sys.executable, "-m", "tubeforge.cli", "video", "scaffold", "demo", "1", "--title", "T", "--out", str(sc_out)],
        cwd=str(iso_dir), env=env_wheel, capture_output=True, text=True,
    )
    assert p_sc.returncode == 0 and (sc_out / "episode.json").is_file()

    # Packaged qa runs cleanly from an installed wheel outside any checkout
    p_qa = subprocess.run(
        [sys.executable, "-m", "tubeforge.cli", "video", "qa", str(ep_dir / "clips" / "s1.mp4"), "--json"],
        cwd=str(iso_dir), env=env_wheel, capture_output=True, text=True,
    )
    assert "gates" in p_qa.stdout

    # Checkout-only `validate` fails cleanly with exit code 2 (not a raw ModuleNotFoundError) from an installed wheel
    p_val = subprocess.run(
        [sys.executable, "-m", "tubeforge.cli", "video", "validate", str(sc_out)],
        cwd=str(iso_dir), env=env_wheel, capture_output=True, text=True,
    )
    assert p_val.returncode == 2 and "repository checkout" in p_val.stderr


def test_failed_duration_leaves_no_outputs_for_resume_and_render_ready_edge_cases(tmp_path):
    from scripts.series import run_episode
    from scripts.series.make_video import promote_staged_video

    # 1. Failed duration validation MUST NOT leave outputs in work/ so run_episode.done('video') stays False
    ep_dir = _write_test_episode(tmp_path / "atomic", with_clip=True)
    ep = load_episode(ep_dir, allow_invalid_licensed=True)
    work = ep_dir / "work"
    stage = work / ".stage"
    stage.mkdir(parents=True)
    for name in ("timeline.json", "video-filter.txt", "cuts.json"):
        (stage / name).write_text("{}", encoding="utf-8")
    # Copy the 2s clip as staged video.mp4, expecting 10.0s -> must fail and promote NOTHING
    (stage / "video.mp4").write_bytes((ep_dir / "clips" / "s1.mp4").read_bytes())
    with pytest.raises(RuntimeError, match="differs from narration duration"):
        promote_staged_video(stage, work, expected_duration=10.0)
    assert not (work / "video.mp4").exists()
    assert not run_episode.done("video", ep)

    # 2. render_ready MUST be False when (a) music is unresolved with --allow-invalid-music, or (b) still png is missing even if video_clip exists
    ep_full = _write_test_episode(tmp_path / "ready", with_clip=True)
    spec_file = ep_full / "episode.json"
    spec_data = json.loads(spec_file.read_text(encoding="utf-8"))
    spec_data["music"]["bed"] = {"licensed": "nonexistent-track-id"}
    spec_file.write_text(json.dumps(spec_data), encoding="utf-8")
    rep_music = validate_episode(ep_full, allow_invalid_music=True)
    assert rep_music["ok"] and not rep_music["render_ready"]
    assert any("unresolved licensed track" in w for w in rep_music["warnings"])

    (ep_full / "stills" / "s1.png").unlink()
    rep_still = validate_episode(ep_full, require_assets=True, allow_invalid_music=True)
    assert not rep_still["ok"] and not rep_still["render_ready"]
    assert any("missing still stills/s1.png" in e for e in rep_still["errors"])


def test_interrupted_promotion_recovers_cleanly_on_retry(tmp_path, monkeypatch):
    import os
    from scripts.series import run_episode
    from scripts.series.make_video import DONE_MARKER, PROMOTING_MARKER, promote_staged_video, recover_incomplete_outputs

    ep_dir = _write_test_episode(tmp_path / "midpromo", with_clip=True)
    ep = load_episode(ep_dir, allow_invalid_licensed=True)
    work = ep_dir / "work"
    stage1 = work / ".stage1"
    stage1.mkdir(parents=True)
    for name in ("timeline.json", "video-filter.txt", "cuts.json"):
        (stage1 / name).write_text("{}", encoding="utf-8")
    (stage1 / "video.mp4").write_bytes((ep_dir / "clips" / "s1.mp4").read_bytes())

    # Simulate crash halfway through promotion (after replacing 2 files, failing on the 3rd)
    real_replace = os.replace
    calls = {"n": 0}

    def crash_on_third(src, dst):
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError("simulated crash mid-promotion")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", crash_on_third)
    with pytest.raises(OSError, match="simulated crash mid-promotion"):
        promote_staged_video(stage1, work, expected_duration=2.0)

    # Restore os.replace; verify interrupted promotion is NOT considered done and recovers cleanly!
    monkeypatch.setattr(os, "replace", real_replace)
    assert (work / PROMOTING_MARKER).exists()
    assert not run_episode.done("video", ep)

    moved = recover_incomplete_outputs(work)
    assert len(moved) == 2 and not (work / PROMOTING_MARKER).exists()
    assert all(".incomplete-" in p.name for p in moved)

    # Re-promotion failing on the 5th replace (video.done.json.part -> video.done.json) leaves ALL 4 outputs AND .video-promoting
    stage2 = work / ".stage2"
    stage2.mkdir(parents=True)
    for name in ("timeline.json", "video-filter.txt", "cuts.json"):
        (stage2 / name).write_text("{}", encoding="utf-8")
    (stage2 / "video.mp4").write_bytes((ep_dir / "clips" / "s1.mp4").read_bytes())

    calls2 = {"n": 0}

    def crash_on_fifth(src, dst):
        calls2["n"] += 1
        if calls2["n"] == 5:
            raise OSError("simulated crash replacing done marker")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", crash_on_fifth)
    with pytest.raises(OSError, match="simulated crash replacing done marker"):
        promote_staged_video(stage2, work, expected_duration=2.0)
    monkeypatch.setattr(os, "replace", real_replace)

    # Even though all 4 outputs exist, .video-promoting proves promotion did NOT complete!
    assert (work / PROMOTING_MARKER).exists() and (work / f"{DONE_MARKER}.part").exists()
    assert not run_episode.done("video", ep)
    moved_all = recover_incomplete_outputs(work)
    assert len(moved_all) == 4 and not (work / PROMOTING_MARKER).exists() and not (work / f"{DONE_MARKER}.part").exists()

    # Final clean promotion succeeds, writes completion marker, clears promoting marker, and marks stage done
    stage3 = work / ".stage3"
    stage3.mkdir(parents=True)
    for name in ("timeline.json", "video-filter.txt", "cuts.json"):
        (stage3 / name).write_text("{}", encoding="utf-8")
    (stage3 / "video.mp4").write_bytes((ep_dir / "clips" / "s1.mp4").read_bytes())
    dur = promote_staged_video(stage3, work, expected_duration=2.0)
    assert dur == pytest.approx(2.0, abs=0.2)
    assert (work / DONE_MARKER).is_file() and not (work / PROMOTING_MARKER).exists()
    assert run_episode.done("video", ep)

    # Once complete, a normal run refuses to overwrite completed outputs
    with pytest.raises(FileExistsError, match="already exists"):
        recover_incomplete_outputs(work)

    # Corrupt video.done.json makes done('video', ep) return False; legacy episodes without video.done.json stay done=True
    (work / DONE_MARKER).write_text("{corrupt", encoding="utf-8")
    assert not run_episode.done("video", ep)
    (work / DONE_MARKER).unlink()
    assert run_episode.done("video", ep)  # explicit legacy compatibility when all 4 non-empty outputs exist

    # Concurrent render-vs-redo protection: while make_video holds video_work_lock, set_aside('video', ep) MUST refuse
    from scripts.series.episode_spec import video_work_lock
    (work / PROMOTING_MARKER).write_text('{"started": 1}', encoding="utf-8")
    with video_work_lock(work):
        with pytest.raises(RuntimeError, match="already running"):
            run_episode.set_aside("video", ep)
        # Lock prevented redo from deleting .video-promoting or touching any promoted output
        assert (work / PROMOTING_MARKER).exists() and (work / "video.mp4").exists()

    # After lock is released, run_episode.set_aside('video', ep) moves outputs & clears markers cleanly
    run_episode.set_aside("video", ep)
    assert not (work / DONE_MARKER).exists() and not (work / PROMOTING_MARKER).exists()
    assert not run_episode.done("video", ep)
    assert recover_incomplete_outputs(work) == []



