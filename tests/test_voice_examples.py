import json

from tubeforge.media import voice_examples as vx


def test_listing_reads_meta_skips_folders_without_audio_and_never_leaves_the_root(tmp_path):
    good = tmp_path / "laravel-kokoro"
    good.mkdir()
    (good / "voice.m4a").write_bytes(b"x" * 10)
    (good / "meta.json").write_text(json.dumps({"title": "Kokoro example", "verdict": "Example only, not for upload."}), encoding="utf-8")
    (tmp_path / "no-audio").mkdir()
    rows = vx.listing(tmp_path, lambda p: {"host_path": "/h/" + p.name, "scp": "scp ua:/h/x .", "ignored": 1})
    assert [r["slug"] for r in rows] == ["laravel-kokoro"]
    row = rows[0]
    assert row["title"] == "Kokoro example" and row["verdict"].startswith("Example only") and row["size_bytes"] == 10
    assert row["url"] == "/api/voice-examples/laravel-kokoro/audio" and row["download_url"].endswith("?download=true")
    assert row["scp"] == "scp ua:/h/x ." and "ignored" not in row
    assert vx.audio_path(tmp_path, "laravel-kokoro") == (good / "voice.m4a").resolve()
    for bad in ("../etc", "no-audio", "missing", "UPPER", ""):
        assert vx.audio_path(tmp_path, bad) is None


def test_listing_of_a_missing_root_is_empty(tmp_path):
    assert vx.listing(tmp_path / "absent") == []
