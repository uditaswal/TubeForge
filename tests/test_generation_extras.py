import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

from tubeforge.db.models import Base
from tubeforge.reference import generation_extras as gx
from tubeforge.reference import manual_import as mi
from tubeforge.reference.manual_import import Entry

@pytest.fixture
def env(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg required")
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


def test_pack_notes_is_reproducible_and_preserves_study_files(tmp_path):
    from scripts.system_design.pack_notes import NOTES_ROOT

    script = NOTES_ROOT.parents[1] / "scripts" / "system_design" / "pack_notes.py"
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    for output in (first, second):
        subprocess.run([sys.executable, str(script), str(output)], cwd=tmp_path, check=True)
    assert first.read_bytes() == second.read_bytes()
    expected = sorted(path.relative_to(NOTES_ROOT).as_posix() for path in
                      [*NOTES_ROOT.glob("*.md"), *NOTES_ROOT.glob("code/*.py")])
    with ZipFile(first) as archive:
        assert archive.namelist() == expected
        assert "00-start-here.md" in expected
        assert "code/capacity.py" in expected
        for name in expected:
            assert archive.read(name) == (NOTES_ROOT / name).read_bytes()


def test_notes_manifest_and_authenticated_download(env):
    from fastapi.testclient import TestClient

    from scripts.attach_generation_files import main as attach_files
    from scripts.system_design.pack_notes import pack_notes
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings

    _, job_id, tmp = env
    source = tmp / "study-notes.zip"
    pack_notes(source)
    manifest = tmp / "manifest.json"
    manifest.write_text(json.dumps({"jobs": [{"job_id": job_id[:12], "files": {"notes": source.name}}]}))
    database_url = f"sqlite:///{tmp / 'db.sqlite'}"
    args = [str(manifest), "--db", database_url, "--artifact-root", str(tmp / "artifacts"),
            "--base", str(tmp), "--no-backup"]
    assert attach_files(args) == 0
    assert (tmp / "artifacts" / job_id / "notes.zip").read_bytes() == source.read_bytes()

    settings = Settings(app=AppConfig(name="TubeForge test", environment="test"), auth=AuthConfig(enabled=True),
                        database=DatabaseConfig(url=database_url))
    settings.pipeline.voice.artifact_root = tmp / "artifacts"
    with TestClient(create_app(settings), follow_redirects=False) as client:
        url = f"/api/jobs/{job_id}/artifacts/notes?download=1"
        assert client.get(url).status_code == 401
        client.app.state.runtime.auth.create_admin("operator", "local-notes-test-passphrase")
        assert client.post("/login", json={"username": "operator", "password": "local-notes-test-passphrase"}).status_code == 200
        response = client.get(f"/api/jobs/{job_id}/details")
        assert response.status_code == 200
        details = response.json()
        notes = next(item for item in details["items"] if item["name"] == "notes")
        assert notes["group"] == "download" and notes["available"]
        assert notes["size_bytes"] == source.stat().st_size
        assert "text" not in notes and notes["label"] not in details["missing"]
        assert notes["download_url"] == url
        response = client.get(url)
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        assert response.headers["content-disposition"] == f'attachment; filename="{job_id[:12]}-notes.zip"'
        assert response.content == source.read_bytes()
        with ZipFile(io.BytesIO(response.content)) as archive:
            assert archive.testzip() is None
        Path(tmp / "artifacts" / job_id / "notes.zip").unlink()
        details = client.get(f"/api/jobs/{job_id}/details").json()
        assert not next(item for item in details["items"] if item["name"] == "notes")["available"]
        assert client.get(url).status_code == 410


@pytest.mark.parametrize(("name", "message"), [
    ("notes.txt", r"expected a \.zip"),
    ("notes.zip", "expected a valid ZIP"),
])
def test_attach_notes_rejects_non_zip(env, name, message):
    runtime, job_id, tmp = env
    source = tmp / name
    source.write_text("Study notes")
    with pytest.raises(ValueError, match=message):
        gx.attach(runtime, job_id, {"notes": source}, tmp / "artifacts", dry_run=True)


@pytest.mark.parametrize(("raw", "text", "count", "characters", "omitted", "summary"), [
    ("  #Tag One\n tag one, , ##Tech\r\n # , Tag THREE  ", "Tag One, Tech, Tag THREE", 3, 24, 0,
     "3 tags · 24/500 characters · 1 duplicate removed"),
    ("é" * 496 + ", 🎬x, too long, z", "é" * 496 + ", 🎬x", 2, 500, 2,
     "2 tags · 500/500 characters · 2 omitted at the limit"),
    ("x" * 499 + ", Y, x, Z", "x" * 499, 1, 499, 3,
     "1 tag · 499/500 characters · 3 omitted at the limit"),
    ("x" * 501 + ", short", "", 0, 0, 2, "0 tags · 0/500 characters · 2 omitted at the limit"),
    (" #,\r\n , ", "", 0, 0, 0, "0 tags · 0/500 characters"),
])
def test_normalize_tags(raw, text, count, characters, omitted, summary):
    from tubeforge.api.app import DASHBOARD_HTML

    expected = {"text": text, "count": count, "characters": characters, "omitted": omitted, "summary": summary}
    assert gx.normalize_tags(raw) == expected

    quickjs = pytest.importorskip("quickjs")
    context = quickjs.Context()
    helpers = DASHBOARD_HTML.split("function normalizeYoutubeTags(", 1)[1].split("async function openDetails(", 1)[0]
    context.eval("function normalizeYoutubeTags(" + helpers)
    assert json.loads(context.eval(f"JSON.stringify(normalizeYoutubeTags({json.dumps(raw)}))")) == expected


def test_details_api_exposes_copyable_tags_and_the_original_download(env):
    from fastapi.testclient import TestClient

    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings

    runtime, job_id, tmp = env
    path = tmp / "keyword-source.txt"
    original = "#tag one\nTag Two, TAG ONE\ntag three"
    path.write_text(original, encoding="utf-8")
    gx.attach(runtime, job_id, {"tags": path}, tmp / "artifacts")
    settings = Settings(app=AppConfig(name="TubeForge test", environment="test"), auth=AuthConfig(enabled=True),
                        database=DatabaseConfig(url=f"sqlite:///{tmp / 'db.sqlite'}"))
    settings.pipeline.voice.artifact_root = tmp / "artifacts"
    with TestClient(create_app(settings)) as client:
        client.app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        assert client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"}).status_code == 200
        response = client.get(f"/api/jobs/{job_id}/details")
        assert response.status_code == 200
        data = response.json()
        tags = next(item for item in data["items"] if item["name"] == "tags")
        assert tags["label"] == "Tags" and tags["group"] == "text"
        assert tags["text"] == "tag one, Tag Two, tag three"
        assert tags["summary"] == "3 tags · 27/500 characters · 1 duplicate removed"
        assert "Tags" not in data["missing"]
        assert client.get(tags["download_url"]).text == original
        assert 'id="pkgCopyTags" disabled>Copy tags</button>' in client.get("/").text


@pytest.mark.parametrize("clipboard_rejects", [False, True])
def test_copy_tags_reports_clipboard_result(clipboard_rejects):
    from tubeforge.api.app import DASHBOARD_HTML

    quickjs = pytest.importorskip("quickjs")
    context = quickjs.Context()
    helper = DASHBOARD_HTML.split("async function copyYoutubeTags(", 1)[1].split("async function openDetails(", 1)[0]
    context.eval("async function copyYoutubeTags(" + helper)
    context.eval("""
      let written, fallback;
      const button = {
        busy: false,
        hasAttribute: () => button.busy,
        setAttribute: () => {button.busy = true;},
        removeAttribute: () => {button.busy = false;}
      };
      const status = {};
      const window = {prompt: (_, value) => {fallback = value;}};
      const navigator = {clipboard: {writeText: async value => {
        if (reject) throw Error('Clipboard denied');
        written = value;
      }}};
    """)
    context.eval(f"const reject = {json.dumps(clipboard_rejects)}; copyYoutubeTags(button, 'one, two', status);")
    assert context.eval("status.textContent") == "Copying tags…"
    assert context.eval("button.busy") is True
    while context.execute_pending_job():
        pass
    assert context.eval("button.busy") is False
    if clipboard_rejects:
        assert context.eval("fallback") == "one, two"
        assert context.eval("status.textContent") == "Could not copy tags automatically."
    else:
        assert context.eval("written") == "one, two"
        assert context.eval("status.textContent") == "Tags copied."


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
