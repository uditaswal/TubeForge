"""Tests for unified Images+Videos Media Library, separate-key Gemini TTS, and Vertex AI Veo 3.1 connector."""
from __future__ import annotations

import base64
import io
import json
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from tubeforge.api.image_library import register_image_library_routes
from tubeforge.assets.image_catalog import ImageCatalog, canonical_asset_name
from tubeforge.providers.media.vertex_veo import VeoRequest, VertexVeoClient
from tubeforge.providers.voice import google_tts as g


def _tiny_wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x00\x00" * 2400)
    return buf.getvalue()


def test_unified_media_library_images_and_videos_filter_and_naming(tmp_path, monkeypatch):
    lib_root = tmp_path / "lib"
    monkeypatch.setenv("TUBEFORGE_IMAGE_LIBRARY", str(lib_root))
    cat = ImageCatalog(lib_root)

    img_path = tmp_path / "s1.png"
    Image.new("RGB", (540, 960), (40, 20, 60)).save(img_path)
    vid_path = tmp_path / "s2.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=navy:s=540x960:r=24:d=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vid_path)],
        check=True,
    )

    name_img = canonical_asset_name("mahabharata", 11, "s1", "Palace Secret", ".png")
    name_vid = canonical_asset_name("mahabharata", 11, "s2", "Yamuna Ferry", ".mp4")
    assert name_img == "mahabharata_ep11_s1_palace_secret.png"
    assert name_vid == "mahabharata_ep11_s2_yamuna_ferry.mp4"

    r_img, c1 = cat.add(img_path, {"source": "ai", "provider": "codex", "tags": ["ep11", "palace"], "original_name": name_img})
    r_vid, c2 = cat.add(vid_path, {"source": "ai", "provider": "google-flow", "model": "veo-3.1-lite", "tags": ["ep11", "veo"], "original_name": name_vid})
    assert c1 and c2
    assert r_img.media_type == "image"
    assert r_vid.media_type == "video" and r_vid.width == 540 and r_vid.height == 960 and (r_vid.duration_seconds or 0) >= 1.5
    assert cat.thumbnail(r_vid.sha256).is_file()

    # API filtering by media_type + UI page controls
    app = FastAPI()
    fake_runtime = SimpleNamespace(auth=SimpleNamespace(session=lambda _: None, username_for=lambda _: None))
    register_image_library_routes(app, fake_runtime)
    client = TestClient(app)

    all_res = client.get("/api/library/images").json()
    assert all_res["total"] == 2 and len(all_res["images"]) == 2
    vids_res = client.get("/api/library/images", params={"media_type": "video"}).json()
    assert vids_res["total_matching"] == 1 and vids_res["images"][0]["media_type"] == "video"
    imgs_res = client.get("/api/library/images", params={"media_type": "image"}).json()
    assert imgs_res["total_matching"] == 1 and imgs_res["images"][0]["media_type"] == "image"
    assert client.get(f"/api/library/images/{r_vid.sha256}/thumb").status_code == 200
    assert client.get(f"/api/library/images/{r_vid.sha256}/file").status_code == 200

    html = client.get("/library/images").text
    assert 'id="imgType"' in html and 'id="imgSelectedTray"' in html and 'id="imgCopySelected"' in html


def test_separate_keys_for_chirp_and_gemini_tts(tmp_path, monkeypatch):
    seen_headers: list[dict[str, str]] = []
    wav_b64 = base64.b64encode(_tiny_wav()).decode("ascii")

    def fake_transport(url, headers, body, timeout):
        seen_headers.append(dict(headers))
        return 200, json.dumps({"audioContent": wav_b64}).encode("utf-8")

    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "chirp-trial-key")
    monkeypatch.setenv("TUBEFORGE_GEMINI_TTS_KEY", "gemini-separate-key")
    monkeypatch.delenv("TUBEFORGE_GEMINI_TTS_SA_JSON", raising=False)

    client = g.GoogleTtsClient(tmp_path / "tts", transport=fake_transport, cap=lambda: 10000)
    client.synthesize_chirp("नमस्ते")
    client.synthesize("नमस्ते", g.VoiceConfig())

    assert seen_headers[0]["x-goog-api-key"] == "chirp-trial-key"
    assert seen_headers[1]["x-goog-api-key"] == "gemini-separate-key"


def test_vertex_veo_client_polls_caches_and_uses_separate_key(tmp_path, monkeypatch):
    calls: list[tuple[str, dict[str, str]]] = []
    fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64

    def fake_transport(url, headers, body, timeout):
        calls.append((url, dict(headers)))
        if url.endswith(":predictLongRunning"):
            return 200, json.dumps({"name": "projects/p/locations/us-central1/operations/op-1"}).encode("utf-8")
        return 200, json.dumps({
            "done": True,
            "response": {"videos": [{"bytesBase64Encoded": base64.b64encode(fake_mp4).decode("ascii")}]},
        }).encode("utf-8")

    monkeypatch.delenv("TUBEFORGE_VERTEX_VEO_SA_JSON", raising=False)
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_KEY", "veo-only-key")
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_PROJECT", "my-veo-proj")

    img = tmp_path / "start.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(img)
    client = VertexVeoClient(tmp_path / "veo-cache", transport=fake_transport, sleep=lambda _: None)
    req = VeoRequest(image_path=img, prompt="mist rising on river", duration_seconds=8)

    r1 = client.generate(req)
    assert not r1.cached and r1.billed_seconds == 8 and r1.mp4_path.read_bytes() == fake_mp4
    assert len(calls) == 2 and calls[0][1]["x-goog-api-key"] == "veo-only-key"

    # Second identical call hits cache with zero API calls
    r2 = client.generate(req)
    assert r2.cached and r2.billed_seconds == 0 and len(calls) == 2


def test_gemini_strict_credential_isolation_and_kahani_readiness(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "chirp-only-key")
    monkeypatch.delenv("TUBEFORGE_GEMINI_TTS_KEY", raising=False)
    monkeypatch.delenv("TUBEFORGE_GEMINI_TTS_SA_JSON", raising=False)
    monkeypatch.delenv("TUBEFORGE_GEMINI_ALLOW_LEGACY_KEY", raising=False)

    client = g.GoogleTtsClient(tmp_path / "tts", cap=lambda: 10000)
    assert client.key_is_set and not client.gemini_key_is_set
    with pytest.raises(g.GoogleTtsKeyMissing, match="TUBEFORGE_GEMINI_TTS_SA_JSON"):
        client.synthesize("नमस्ते", g.VoiceConfig())
    # Kahani preflight MUST fail early when only Chirp key is set (matching synthesize())
    with pytest.raises(g.GoogleTtsKeyMissing, match="TUBEFORGE_GEMINI_TTS_SA_JSON"):
        g.kahani_voice(lambda text, voice: (None, 24000), "google", None, client=client)

    # Kahani readiness accepts Gemini-only credential when Chirp key is absent
    monkeypatch.delenv("GOOGLE_TTS_API_KEY", raising=False)
    monkeypatch.setenv("TUBEFORGE_GEMINI_TTS_KEY", "gemini-only-key")
    client2 = g.GoogleTtsClient(tmp_path / "tts2", cap=lambda: 10000)
    assert not client2.key_is_set and client2.gemini_key_is_set
    narrator = g.kahani_voice(lambda text, voice: (None, 24000), "google", None, client=client2)
    assert isinstance(narrator, g.KahaniTts)


def test_vertex_veo_budget_reservation_reconciliation_and_secret_redaction(tmp_path, monkeypatch):
    from tubeforge.providers.media.vertex_veo import VertexVeoBudgetExceeded, VertexVeoError

    secret = "SUPER_SECRET_VEO_TOKEN_1234567890"
    monkeypatch.delenv("TUBEFORGE_VERTEX_VEO_SA_JSON", raising=False)
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_KEY", secret)
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_PROJECT", "my-veo-proj")

    img = tmp_path / "start.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(img)

    # 1. Redaction across 300-char boundary on HTTP error + completed operation error
    boundary_body = ("x" * 290 + secret + "tail").encode("utf-8")
    redacted = VertexVeoClient._redact(boundary_body, secret)
    assert "SUPER_SECRET" not in redacted and "[REDACTED]" in redacted

    def op_error_transport(url, headers, body, timeout):
        if url.endswith(":predictLongRunning"):
            return 200, json.dumps({"name": "ops/op-err"}).encode("utf-8")
        return 200, json.dumps({"done": True, "error": {"message": f"Denied for key {secret}"}}).encode("utf-8")

    err_client = VertexVeoClient(tmp_path / "veo-err", transport=op_error_transport, sleep=lambda _: None, cap_seconds=lambda: 32)
    with pytest.raises(VertexVeoError) as exc_info:
        err_client.generate(VeoRequest(image_path=img, prompt="err test", duration_seconds=8))
    assert secret not in str(exc_info.value) and "[REDACTED]" in str(exc_info.value)

    # 2. Interrupted operation reconciles on retry without duplicate :predictLongRunning or double reserve
    fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
    starts, polls = [], []

    def flaky_transport(url, headers, body, timeout):
        if url.endswith(":predictLongRunning"):
            starts.append(url)
            return 200, json.dumps({"name": "ops/op-resume"}).encode("utf-8")
        polls.append(url)
        if len(polls) == 1:
            return 200, json.dumps({"done": False}).encode("utf-8")  # triggers max_polls=1 timeout
        return 200, json.dumps({"done": True, "response": {"videos": [{"bytesBase64Encoded": base64.b64encode(fake_mp4).decode("ascii")}]}}).encode("utf-8")

    # Cap is exactly 8s: a duplicate reserve would raise VertexVeoBudgetExceeded!
    client = VertexVeoClient(tmp_path / "veo-resume", transport=flaky_transport, sleep=lambda _: None, cap_seconds=lambda: 8, max_polls=1)
    req = VeoRequest(image_path=img, prompt="resume test", duration_seconds=8)
    with pytest.raises(VertexVeoError, match="timed out"):
        client.generate(req)
    assert len(starts) == 1 and client.ledger.total() == 8

    # Retry reconciles saved pending operation with zero new :predictLongRunning calls
    res = client.generate(req)
    assert not res.cached and len(starts) == 1 and res.billed_seconds == 0 and client.ledger.total() == 8

    # 3. Exceeding cap refuses before calling provider
    with pytest.raises(VertexVeoBudgetExceeded):
        client.generate(VeoRequest(image_path=img, prompt="second clip", duration_seconds=8))


def test_vertex_veo_uncertain_start_refuses_resubmit_and_concurrent_same_key_is_idempotent(tmp_path, monkeypatch):
    import threading
    import time
    from tubeforge.providers.media.vertex_veo import VertexVeoError, VertexVeoUncertainSubmission

    monkeypatch.delenv("TUBEFORGE_VERTEX_VEO_SA_JSON", raising=False)
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_KEY", "veo-race-key")
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_PROJECT", "my-veo-proj")

    img = tmp_path / "start.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(img)

    # 1. Network drop DURING :predictLongRunning leaves 'submitting' state; retry MUST refuse resubmission
    submit_attempts = []

    def drop_on_start(url, headers, body, timeout):
        submit_attempts.append(url)
        raise VertexVeoError("simulated network timeout after request sent")

    c_drop = VertexVeoClient(tmp_path / "veo-drop", transport=drop_on_start, sleep=lambda _: None, cap_seconds=lambda: 64)
    req_drop = VeoRequest(image_path=img, prompt="uncertain start", duration_seconds=8)
    with pytest.raises(VertexVeoError, match="simulated network timeout"):
        c_drop.generate(req_drop)
    assert len(submit_attempts) == 1 and c_drop.ledger.total() == 8

    with pytest.raises(VertexVeoUncertainSubmission, match="Refusing automatic resubmission"):
        c_drop.generate(req_drop)
    assert len(submit_attempts) == 1  # zero duplicate submission!

    # 2. Two concurrent callers for the EXACT same request serialize via per-key lock: only ONE submission & ONE charge
    fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
    race_starts = []

    def slow_transport(url, headers, body, timeout):
        if url.endswith(":predictLongRunning"):
            race_starts.append(url)
            time.sleep(0.15)
            return 200, json.dumps({"name": "ops/op-race"}).encode("utf-8")
        return 200, json.dumps({"done": True, "response": {"videos": [{"bytesBase64Encoded": base64.b64encode(fake_mp4).decode("ascii")}]}}).encode("utf-8")

    c_race = VertexVeoClient(tmp_path / "veo-race", transport=slow_transport, sleep=lambda _: None, cap_seconds=lambda: 64)
    req_race = VeoRequest(image_path=img, prompt="concurrent clip", duration_seconds=8)
    results = []
    errors = []

    def worker():
        try:
            results.append(c_race.generate(req_race))
        except Exception as exc:
            errors.append(exc)

    t1, t2 = threading.Thread(target=worker), threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()
    assert not errors and len(results) == 2
    assert len(race_starts) == 1 and c_race.ledger.total() == 8
    assert sorted(r.cached for r in results) == [False, True]
    assert sum(r.billed_seconds for r in results) == 8

    # 3. Corrupt / unreadable / dangling symlink / unknown status / completed-without-clip MUST fail closed
    import os
    corrupt_calls = []
    fsynced_inodes: list[tuple[int, int]] = []
    fsynced_before_submit: list[set[tuple[int, int]]] = []

    def fail_closed_transport(url, headers, body, timeout):
        corrupt_calls.append(url)
        if url.endswith(":predictLongRunning"):
            fsynced_before_submit.append(set(fsynced_inodes))
            return 200, json.dumps({"name": "ops/op-recovered"}).encode("utf-8")
        return 200, json.dumps({"done": True, "response": {"videos": [{"bytesBase64Encoded": base64.b64encode(fake_mp4).decode("ascii")}]}}).encode("utf-8")

    c_corrupt = VertexVeoClient(tmp_path / "veo-corrupt", transport=fail_closed_transport, sleep=lambda _: None, cap_seconds=lambda: 64)
    req_corrupt = VeoRequest(image_path=img, prompt="corrupt op test", duration_seconds=8)
    from tubeforge.providers.media.vertex_veo import veo_cache_key
    op_file = c_corrupt.ops_dir / f"{veo_cache_key(req_corrupt)}.json"
    op_file.parent.mkdir(parents=True, exist_ok=True)
    for bad_payload in ("{truncated json", "[]", '{"unexpected": 1}', '{"status": "pending"}', '{"status": "pending", "operation_name": ""}'):
        op_file.write_text(bad_payload, encoding="utf-8")
        with pytest.raises(VertexVeoUncertainSubmission, match="unreadable or corrupt"):
            c_corrupt.generate(req_corrupt)

    # Unknown status or 'completed' with missing cached MP4 must ALSO fail closed (no silent double-billing)
    for uncertain_payload in ('{"status": "mystery"}', '{"status": "completed", "operation_name": "ops/op-old"}'):
        op_file.write_text(uncertain_payload, encoding="utf-8")
        with pytest.raises(VertexVeoUncertainSubmission, match="Refusing automatic resubmission"):
            c_corrupt.generate(req_corrupt)

    # Dangling symlink at op_file must fail closed (not be treated as absent)
    op_file.unlink()
    op_file.symlink_to(tmp_path / "missing-target.json")
    with pytest.raises(VertexVeoUncertainSubmission, match="unreadable or corrupt"):
        c_corrupt.generate(req_corrupt)
    op_file.unlink()

    # Unreadable file (OSError / PermissionError) fails closed
    op_file.write_text('{"status": "pending", "operation_name": "ops/op-perm"}', encoding="utf-8")
    real_read_text = Path.read_text

    def fail_read_op(self, *args, **kwargs):
        if self == op_file:
            raise PermissionError("simulated unreadable operation record")
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fail_read_op)
    with pytest.raises(VertexVeoUncertainSubmission, match="unreadable or corrupt"):
        c_corrupt.generate(req_corrupt)
    monkeypatch.setattr(Path, "read_text", real_read_text)
    assert corrupt_calls == [] and c_corrupt.ledger.total() == 0

    # 4. Explicit force_resubmit=True recovers from BOTH corrupt JSON AND stuck 'pending' records,
    #    and explicitly fsyncs the ledger file + ledger parent directory BEFORE calling :predictLongRunning
    real_fsync = os.fsync

    def spy_fsync(fd: int) -> None:
        st = os.fstat(fd)
        fsynced_inodes.append((st.st_dev, st.st_ino))
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy_fsync)

    # 4a. Recover from a corrupt JSON op record with force_resubmit=True (ledger created here -> file + dir fsync)
    op_file.write_text("{truncated json", encoding="utf-8")
    res_corrupt_forced = c_corrupt.generate(req_corrupt, force_resubmit=True)
    assert not res_corrupt_forced.cached and res_corrupt_forced.mp4_path.is_file()
    assert sum(1 for u in corrupt_calls if u.endswith(":predictLongRunning")) == 1
    assert c_corrupt.ledger.total() == 8
    ledger_st = c_corrupt.ledger.path.stat()
    ledger_dir_st = c_corrupt.ledger.path.parent.stat()
    ops_dir_st = c_corrupt.ops_dir.stat()
    assert (ledger_st.st_dev, ledger_st.st_ino) in fsynced_before_submit[0]
    assert (ledger_dir_st.st_dev, ledger_dir_st.st_ino) in fsynced_before_submit[0]
    assert (ops_dir_st.st_dev, ops_dir_st.st_ino) in fsynced_before_submit[0]

    # 4b. Recover from a stuck 'pending' op record with force_resubmit=True (does not poll dead op_name; re-fsyncs ledger before submit)
    fsynced_inodes.clear()
    res_corrupt_forced.mp4_path.unlink()
    op_file.write_text('{"status": "pending", "operation_name": "ops/dead-expired-op"}', encoding="utf-8")
    res_pending_forced = c_corrupt.generate(req_corrupt, force_resubmit=True)
    assert not res_pending_forced.cached and res_pending_forced.mp4_path.is_file()
    assert sum(1 for u in corrupt_calls if u.endswith(":predictLongRunning")) == 2
    assert c_corrupt.ledger.total() == 16
    assert (ledger_st.st_dev, ledger_st.st_ino) in fsynced_before_submit[1]



