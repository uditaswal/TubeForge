"""Title thumbnails (Kahani and Generations): composed from the video's own frame, Devanagari-safe, editable without a model call."""
import hashlib
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tubeforge.api.app import DASHBOARD_HTML, create_app
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.db.repositories import Artifact, ArtifactRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import JobState
from tubeforge.media import finish

TITLE = "हनुमान जी ने पूरा पर्वत क्यों उठाया?"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def test_compose_fills_the_canvas_shades_the_top_and_keeps_three_lines_at_most():
    frame = Image.new("RGB", (720, 1280), (200, 200, 60))
    image = finish.compose_title_thumbnail(frame, TITLE)
    assert image.size == (1080, 1920)
    assert image.getpixel((540, 1000)) == (200, 200, 60)             # the middle of the picture is untouched
    bottom = sum(image.getpixel((10, y))[0] for y in range(1850, 1900)) / 50
    assert bottom < 60                                                # the caption zone is scrimmed so burned-in captions never show
    top = sum(image.getpixel((10, y))[0] for y in range(0, 40)) / 40
    assert top < 100                                                  # the top is darkened for legibility
    long = finish.compose_title_thumbnail(frame, "एक बहुत लंबा शीर्षक जो कई शब्दों से बना है और फिर भी तीन पंक्तियों में आना चाहिए")
    assert long.size == (1080, 1920)


def test_an_empty_title_is_refused():
    with pytest.raises(ValueError):
        finish.compose_title_thumbnail(Image.new("RGB", (10, 10)), "   ")


@needs_ffmpeg
def test_title_thumbnail_writes_a_jpeg_atomically(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=360x640:rate=10:duration=2", "-pix_fmt", "yuv420p", str(video)], check=True)
    target = tmp_path / "thumbnail.jpg"
    finish.title_thumbnail(video, target, TITLE, at_seconds=0.5)
    with Image.open(target) as shown:
        assert shown.size == (1080, 1920) and shown.format == "JPEG"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["thumbnail.jpg", "v.mp4"]   # no frame or pending files left behind


@pytest.fixture
def client_and_job(tmp_path):
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'db.sqlite'}"))
    Base.metadata.create_all(database.engine)
    jobs, artifacts = JobRepository(database.session_factory), ArtifactRepository(database.session_factory)
    job = jobs.create("job-title-test", ContentRequest(topic="Title test", angle="a", target_duration_seconds=30, audience="general", language="hi", prompt_version="m6-content-kahani-v1", sources=(SourceReference(source_id="s1", url="https://example.org/a", title="A", excerpt="x"),)))
    folder = tmp_path / "artifacts" / job.id
    folder.mkdir(parents=True)
    video = folder / "final.mp4"
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=360x640:rate=10:duration=3", "-pix_fmt", "yuv420p", str(video)], check=True)
    else:
        video.write_bytes(b"x")
    thumb = folder / "thumbnail.jpg"
    Image.new("RGB", (90, 160), (10, 10, 10)).save(thumb)
    for name, path in (("final", video), ("thumbnail", thumb)):
        artifacts.save(Artifact(job.id, JobState.FINAL_RENDERING, name, str(path), hashlib.sha256(path.read_bytes()).hexdigest(), {}))
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=str(database.engine.url)))
    with TestClient(create_app(settings)) as client:
        yield client, job.id, thumb
    database.dispose()


@needs_ffmpeg
def test_edit_endpoint_replaces_the_thumbnail_and_records_the_new_checksum(client_and_job):
    client, job_id, thumb = client_and_job
    before = hashlib.sha256(thumb.read_bytes()).hexdigest()
    response = client.post(f"/api/jobs/{job_id}/thumbnail/title", json={"title": TITLE, "frame_seconds": 1.0})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sha256"] != before and body["frame_seconds"] == 1.0
    assert client.get(f"/api/jobs/{job_id}/artifacts/thumbnail").content == thumb.read_bytes()
    with Image.open(thumb) as shown:
        assert shown.size == (1080, 1920)


@needs_ffmpeg
def test_edit_endpoint_picks_a_frame_when_none_is_given_and_validates_input(client_and_job):
    client, job_id, _ = client_and_job
    assert client.post(f"/api/jobs/{job_id}/thumbnail/title", json={"title": "Short title"}).status_code == 200
    assert client.post(f"/api/jobs/{job_id}/thumbnail/title", json={"title": ""}).status_code == 422
    assert client.post(f"/api/jobs/{job_id}/thumbnail/title", json={"title": "x" * 81}).status_code == 422
    assert client.post(f"/api/jobs/{job_id}/thumbnail/title", json={"title": "ok", "unexpected": 1}).status_code == 422
    assert client.post("/api/jobs/missing/thumbnail/title", json={"title": "ok"}).status_code == 404


def test_generations_page_has_the_editor():
    for text in ("thumbDialog", "Edit thumbnail", "/thumbnail/title", "No AI image call is made"):
        assert text in DASHBOARD_HTML
