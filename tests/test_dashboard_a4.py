from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from tubeforge.api.image_library import register_image_library_routes
from tubeforge.assets.image_catalog import ImageCatalog
from tubeforge.docu.images import CatalogedProvider
from tubeforge.docu.storyboard import ImageRequest
from tubeforge.rendering.cutout import catalog as cutout_catalog
from tubeforge.rendering.illustrated.stills import scene_requests


def test_design_api_writer_and_generated_image(tmp_path, monkeypatch):
    monkeypatch.setenv("TUBEFORGE_IMAGE_LIBRARY", str(tmp_path / "library"))
    cat = ImageCatalog()
    image = tmp_path / "reference.png"
    Image.new("RGB", (3, 3), "red").save(image)
    ref = cat.add(image, {"topic": "mahabharata"})[0]
    app = FastAPI()
    register_image_library_routes(app, SimpleNamespace(auth=SimpleNamespace(session=lambda _: None)))
    client = TestClient(app)
    design = {"name": "Arjuna", "category": "mahabharat", "description": "Archer", "fixed_traits": ["blue sash"], "reference_sha256s": [ref.sha256]}
    assert client.put('/api/library/characters', json={**design, 'reference_sha256s': ['0' * 64]}).status_code == 422
    assert client.put('/api/library/characters', json=design).json() == design
    assert client.get('/api/library/characters').json() == [design]
    monkeypatch.setattr(cutout_catalog, 'entries', lambda root=None: [])
    assert 'blue sash' in cutout_catalog.brief()
    plan = SimpleNamespace(scenes=[SimpleNamespace(image_prompt='Arjuna by a river')])
    assert 'blue sash' in scene_requests(plan)[0].prompt

    class FakeProvider:
        name = 'fake'
        def get(self, request, folder):
            assert 'blue sash' in request.prompt
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / request.filename
            Image.new('RGB', (4, 4), 'blue').save(path)
            return path

    request = ImageRequest('scene', 'scene', 'Arjuna by a river', 'digest', 'scene.png')
    CatalogedProvider(FakeProvider(), cat).get(request, tmp_path / 'output')
    result = cat.find(category='mahabharat', source='ai')[0]
    assert result.character == 'Arjuna' and 'blue sash' in result.prompt and result.created_at


def test_final_video_and_category_filters(tmp_path, monkeypatch):
    monkeypatch.setenv('TUBEFORGE_IMAGE_LIBRARY', str(tmp_path / 'library'))
    cat = ImageCatalog()
    image = tmp_path / 'art.png'
    Image.new('RGB', (3, 3), 'red').save(image)
    cat.add(image, {'topic': 'mahabharata'})
    final = tmp_path / 'final.mp4'
    final.write_bytes(b'video')
    job = SimpleNamespace(id='job1', request=SimpleNamespace(topic='Tech lesson', prompt_version='v1'), created_at=datetime.now(timezone.utc))
    artifact = SimpleNamespace(path=str(final), checksum_sha256='a' * 64)
    runtime = SimpleNamespace(auth=SimpleNamespace(session=lambda _: None), jobs=SimpleNamespace(list_recent=lambda **kwargs: [job] if kwargs['offset'] == 0 else []), artifacts=SimpleNamespace(get=lambda *args: artifact))
    app = FastAPI()
    register_image_library_routes(app, runtime)
    client = TestClient(app)
    videos = client.get('/api/library/images?media_type=video&category=tech').json()
    assert videos['total_matching'] == 1 and videos['images'][0]['file_url'] == '/api/jobs/job1/artifacts/final'
    assert client.get('/api/library/images?media_type=video&category=mahabharat').json()['total_matching'] == 0
    assert client.get('/api/library/images?media_type=image&category=mahabharat').json()['total_matching'] == 1
    assert client.get('/api/library/images?category=bad').status_code == 422


def test_saved_design_reaches_writer_prompt_and_codex_command_end_to_end(tmp_path, monkeypatch):
    """Dashboard API -> writer prompt -> scene prompt -> the exact `codex exec` command. Only the paid model call is replaced."""
    import subprocess

    from tubeforge.docu.images import CodexImageProvider
    from tubeforge.providers.content import kahani

    monkeypatch.setenv("TUBEFORGE_IMAGE_LIBRARY", str(tmp_path / "library"))
    cat = ImageCatalog()
    app = FastAPI()
    register_image_library_routes(app, SimpleNamespace(auth=SimpleNamespace(session=lambda _: None)))
    design = {"name": "Arjuna", "category": "mahabharat", "description": "Archer", "fixed_traits": ["blue sash"], "reference_sha256s": []}
    assert TestClient(app).put("/api/library/characters", json=design).status_code == 200

    monkeypatch.setattr(cutout_catalog, "entries", lambda root=None: [
        {"kind": "figure", "character": "krishna", "pose": "stand", "expression": "calm", "aliases": [], "tags": [], "story": "mahabharat"}])
    brief = cutout_catalog.brief()
    prompt, _ = kahani.build_prompt("Arjuna strings his bow", ["operator brief"], art_brief=brief)
    assert "blue sash" in prompt
    # The stored-character list stays under its own heading, after the design records.
    assert brief.index("CHARACTER DESIGN RECORDS") < brief.index("CHARACTERS (id:") < brief.index("- krishna")

    store, sent = tmp_path / "codex-store", []

    def fake_codex(command, **kwargs):
        sent.append(command[-1])
        (store / "0199abcd-0000-7000-8000-000000000001").mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (4, 4), "blue").save(store / "0199abcd-0000-7000-8000-000000000001" / "out.png")
        return subprocess.CompletedProcess(command, 0, stdout="session id: 0199abcd-0000-7000-8000-000000000001\n", stderr="")

    request = scene_requests(SimpleNamespace(scenes=[SimpleNamespace(image_prompt="Arjuna by a river")]))[0]
    CatalogedProvider(CodexImageProvider(run=fake_codex, store=store), cat).get(request, tmp_path / "out")
    assert "preserve these fixed traits" in sent[0] and "blue sash" in sent[0]
    record = cat.find(source="ai")[0]
    assert record.character == "Arjuna" and record.category == "mahabharat"

    # A saved reference picture is attached to the call, not only named by its hash.
    picture = tmp_path / "reference.png"
    Image.new("RGB", (4, 4), "red").save(picture)
    reference, _ = cat.add(picture, {"source": "upload", "category": "mahabharat"})
    assert TestClient(app).put("/api/library/characters", json={**design, "reference_sha256s": [reference.sha256]}).status_code == 200
    commands = []
    again = scene_requests(SimpleNamespace(scenes=[SimpleNamespace(image_prompt="Arjuna in a forest")]))[0]
    CatalogedProvider(CodexImageProvider(run=lambda command, **kw: commands.append(command) or fake_codex(command), store=store),
                      cat).get(again, tmp_path / "out2")
    assert f"--image={cat.abs_path(reference).resolve()}" in commands[0] and commands[0][-2] == "--"
    assert "Keep the same face" in commands[0][-1]


def test_finished_file_cards_do_not_claim_a_writer_or_style():
    from pathlib import Path

    source = (Path(__file__).parents[1] / "src/tubeforge/api/app.py").read_text(encoding="utf-8")
    assert "j.reference_only?' · Added as a finished file: writer and style not recorded':" in source


def test_finished_video_titles_get_the_right_library_category():
    from tubeforge.assets.image_catalog import category_for

    for title in ("महाभारत कथा भाग 2: गंगा अपने बच्चों को नदी में क्यों ले गईं?", "Bhishma's Vow", "आठवें बच्चे को किसने बचाया?"):
        assert category_for(title) == "mahabharat", title
    for title in ("System Design for the AI Era — Ep 03: Latency", "The First Complete DSA Course — Day 4: Arrays",
                  "bare minimum git commands required", "longform-tech"):
        assert category_for(title) == "tech", title
    for title in ("How rain forms", "Rani Lakshmibai (Kahani)", "A capital story", "Dharma Darpan reel 01"):
        assert category_for(title) == "other", title


def test_every_request_builder_attaches_the_design_pictures_and_sheets_leave_them_to_single_drawing(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from PIL import Image
    from tubeforge.assets import image_catalog
    from tubeforge.docu.images import ImageRequest, SheetImageProvider
    from tubeforge.rendering.illustrated import stills

    monkeypatch.setattr(image_catalog, "default_root", lambda: tmp_path / "lib")
    catalog = ImageCatalog()
    picture = tmp_path / "rama.png"
    Image.new("RGB", (64, 64), (10, 80, 160)).save(picture)
    record, _ = catalog.add(picture, {"source": "ai", "provider": "codex", "prompt": "Rama"})
    catalog.save_design({"name": "Rama", "category": "other", "description": "prince", "fixed_traits": ["blue skin"],
                         "reference_sha256s": [record.sha256]})
    plan = SimpleNamespace(scenes=[SimpleNamespace(image_prompt="Rama draws the bow"), SimpleNamespace(image_prompt="an empty forest")])
    with_design, without = stills.scene_requests(plan)
    assert with_design.references and not without.references
    commands = []
    provider = SheetImageProvider(run=lambda command, **kw: commands.append(command) or SimpleNamespace(stdout="", stderr="", returncode=1),
                                  store=tmp_path / "store")
    provider.prepare([with_design], tmp_path / "out")
    assert commands == []
