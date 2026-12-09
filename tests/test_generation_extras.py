import shutil
import subprocess

import pytest

from tubeforge.db.models import Base
from tubeforge.reference import generation_extras as gx
from tubeforge.reference import manual_import as mi
from tubeforge.reference.manual_import import Entry

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required")


@pytest.fixture
def env(tmp_path):
    from types import SimpleNamespace
    from tubeforge.core.config import DatabaseConfig
    from tubeforge.db.repositories import ArtifactRepository, JobRepository
    from tubeforge.db.session import create_database

    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'db.sqlite'}"))
    Base.metadata.create_all(database.engine)
    runtime = SimpleNamespace(database=database, jobs=JobRepository(database.session_factory), artifacts=ArtifactRepository(database.session_factory))
    video = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x284:d=30:r=10", "-f", "lavfi", "-i", "sine=d=30", "-shortest",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    result, = mi.import_entries(runtime, [Entry(video, "My Reel")], tmp_path / "artifacts")
    assert result.job_id, result.detail
    yield runtime, result.job_id, tmp_path
    database.dispose()


def test_attach_registers_files_converts_audio_and_sets_description(env):
    runtime, job_id, tmp = env
    (tmp / "d.txt").write_text("Hook line\n\nCredits: Kevin MacLeod", encoding="utf-8")
    (tmp / "c.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=d=2", str(tmp / "voice.wav")], check=True)
    files = {"description": tmp / "d.txt", "captions": tmp / "c.srt", "audio_voice": tmp / "voice.wav"}
    first = gx.attach(runtime, job_id, files, tmp / "artifacts")
    assert [a.action for a in first] == ["attached"] * 3
    stored = {a.name: a for a in runtime.artifacts.list_for_job(job_id)}
    assert stored["audio_voice"].path.endswith("audio_voice.mp3")
    assert runtime.jobs.video_description(job_id).startswith("Hook line")
    # same bytes: nothing changes (audio is re-encoded, so it counts as replaced; text is unchanged)
    again = {a.name: a.action for a in gx.attach(runtime, job_id, {"captions": tmp / "c.srt"}, tmp / "artifacts")}
    assert again == {"captions": "unchanged"}


def test_attach_rejects_unknown_kinds_and_missing_files(env):
    runtime, job_id, tmp = env
    with pytest.raises(ValueError, match="unknown file kinds"):
        gx.attach(runtime, job_id, {"memes": tmp / "x"}, tmp / "artifacts")
    with pytest.raises(FileNotFoundError):
        gx.attach(runtime, job_id, {"research": tmp / "nope.md"}, tmp / "artifacts")
    with pytest.raises(KeyError):
        gx.attach(runtime, "no-such-job", {}, tmp / "artifacts")


def test_details_lists_files_with_locations_and_inline_text(env):
    runtime, job_id, tmp = env
    (tmp / "r.md").write_text("# Research\nsource A", encoding="utf-8")
    (tmp / "cr.txt").write_text("Music: X (CC BY 4.0)", encoding="utf-8")
    gx.attach(runtime, job_id, {"research": tmp / "r.md", "credits": tmp / "cr.txt"}, tmp / "artifacts")
    data = gx.details(runtime, job_id, lambda p: {"host_path": "/srv/" + p.name, "scp": "scp h:/srv/" + p.name + " ."})
    names = [i["name"] for i in data["items"]]
    assert names[0] == "final" and "research" in names
    research = next(i for i in data["items"] if i["name"] == "research")
    assert research["text"].startswith("# Research") and research["scp"].startswith("scp ")
    assert data["credits"] == "Music: X (CC BY 4.0)"
    assert "Description" in data["missing"] and "Research before the video" not in data["missing"]


def test_series_description_is_hinglish_with_source_credits_and_disclosure():
    from scripts.series.package_episode import describe
    spec = {"title": "शंतनु का वचन", "source": "K. M. Ganguli translation, sections XCVI", "thumbnail": {"headline_roman": "Shantanu ka vachan"},
            "captions": [["Raja ka vachan|toot jata"], ["Ganga ke kinare", "Shantanu"], ["Bhishm ne kaha"], ["Next part mein dekhe."]]}
    text = describe(spec, '"Big Drumming" Kevin MacLeod (incompetech.com)\nCC BY 4.0', 3)
    assert text.startswith("Raja ka vachan toot jata")
    assert "Bhaag 3" in text and "gutenberg.org" in text and "Kevin MacLeod" in text and "AI" in text
    assert "#Bhishma" in text and "#Shantanu" in text and " kal." not in text


def test_srt_formats_times_and_line_breaks():
    from tubeforge.reference.video_package import srt
    out = srt([(0.0, 2.76, "a|b"), (3661.5, 3662.0, "c")])
    assert out.startswith("1\n00:00:00,000 --> 00:00:02,760\na\nb\n")
    assert "01:01:01,500 --> 01:01:02,000" in out
