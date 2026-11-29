"""Revising a clip of an uploaded recording restores the stored file, never a download."""
import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from tubeforge.clips import revision_source as source
from tubeforge.clips.engine import ClipEngine, ClipRequest, FileClipStore

UPLOAD_ID = "c" * 32


@pytest.fixture
def stored(tmp_path, monkeypatch):
    root = tmp_path / "uploads"
    (root / "sources").mkdir(parents=True)
    monkeypatch.setenv("TUBEFORGE_CLIP_UPLOAD_ROOT", str(root))
    path = root / "sources" / f"{UPLOAD_ID}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x112:r=30:d=6", "-f", "lavfi", "-i", "sine=frequency=500:duration=6",
                    "-c:v", "libx264", "-threads", "1", "-c:a", "aac", "-shortest", str(path)], check=True)
    monkeypatch.setattr(source, "materialize_clip_source", lambda *a, **k: pytest.fail("an upload must never be downloaded"))
    request = ClipRequest(url=f"upload://{UPLOAD_ID}.mp4", source_type="upload", work_dir=tmp_path / "work")
    words = {"version": 2, "words": [{"text": "Hello", "start": 1000, "end": 1400}, {"text": "there", "start": 4000, "end": 4400}], "utterances": []}
    segment = {"start_time": "1.0", "end_time": "4.4", "source_ranges": [[1.0, 4.4]], "exact_edit": True}
    return request, words, segment, path


def test_stored_upload_is_restored_without_a_download_and_words_keep_their_time(stored):
    request, words, segment, path = stored
    engine = ClipEngine(FileClipStore(request.work_dir / "state"))
    result = asyncio.run(engine.prepare_revision(request, video_id=UPLOAD_ID, segment=segment, transcript_data=words, duration=6.0))
    restored = Path(result.video_path)
    assert restored.read_bytes() == path.read_bytes()
    assert json.loads(restored.with_suffix(".transcript_cache.json").read_text())["words"][0]["start"] == 1000  # source time == file time


def test_a_reclaimed_upload_says_so(stored):
    request, words, segment, path = stored
    path.unlink()
    engine = ClipEngine(FileClipStore(request.work_dir / "state"))
    with pytest.raises(ValueError, match="upload it again"):
        asyncio.run(engine.prepare_revision(request, video_id=UPLOAD_ID, segment=segment, transcript_data=words, duration=6.0))


def test_a_range_beyond_the_stored_file_is_rejected(stored):
    request, words, segment, _ = stored
    segment = {**segment, "source_ranges": [[4.0, 9.0]], "end_time": "9.0"}
    engine = ClipEngine(FileClipStore(request.work_dir / "state"))
    with pytest.raises(Exception):
        asyncio.run(engine.prepare_revision(request, video_id=UPLOAD_ID, segment=segment, transcript_data=words, duration=6.0))
