"""Images page/API: sign-in required, traversal blocked, listing and filters, thumbnails served by id only."""
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tubeforge.api.app import create_app
from tubeforge.assets.image_catalog import ImageCatalog
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings

PASSWORD = "a-long-test-password"


@pytest.fixture
def world(tmp_path, monkeypatch):
    library = tmp_path / "lib"
    monkeypatch.setenv("TUBEFORGE_IMAGE_LIBRARY", str(library))
    catalog = ImageCatalog(library)
    shas = {}
    for name, colour, meta in (("ai", (200, 0, 0), {"source": "ai", "prompt": "a red river at dawn", "model": "m"}),
                               ("stock", (0, 200, 0), {"source": "stock", "search_query": "green hill", "licence": "CC0", "creator": "Pat"})):
        path = tmp_path / f"{name}.png"
        Image.new("RGB", (64, 48), colour).save(path)
        shas[name] = catalog.add(path, meta)[0].sha256
    (tmp_path / "secret.txt").write_text("top secret")
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'a.db'}"), auth=AuthConfig(enabled=True))
    settings.pipeline.voice.artifact_root = tmp_path / "artifacts"
    from sqlalchemy import create_engine
    from tubeforge.db.models import Base
    Base.metadata.create_all(create_engine(f"sqlite:///{tmp_path / 'a.db'}"))
    app = create_app(settings)
    with TestClient(app) as client:
        yield app, client, shas


def signed_in(app, client):
    app.state.runtime.auth.create_admin("operator", PASSWORD)
    assert client.post("/login", json={"username": "operator", "password": PASSWORD}).status_code == 200


def test_requires_sign_in(world):
    _app, client, shas = world
    assert client.get("/api/library/images").status_code == 401
    assert client.get(f"/api/library/images/{shas['ai']}/thumb").status_code == 401
    assert client.get(f"/api/library/images/{shas['ai']}/file").status_code == 401
    assert client.get("/library/images", follow_redirects=False).status_code == 303


def test_listing_filters_and_files(world):
    app, client, shas = world
    signed_in(app, client)
    data = client.get("/api/library/images").json()
    assert data["total"] == 2 and {i["source"] for i in data["images"]} == {"ai", "stock"}
    assert all("path" not in i for i in data["images"])
    assert [i["sha256"] for i in client.get("/api/library/images?source=stock").json()["images"]] == [shas["stock"]]
    assert [i["sha256"] for i in client.get("/api/library/images?q=river").json()["images"]] == [shas["ai"]]
    assert client.get("/api/library/images?q=zzz").json()["total_matching"] == 0
    assert client.get("/api/library/images?source=nope").status_code == 422
    detail = client.get(f"/api/library/images/{shas['stock']}").json()
    assert detail["licence"] == "CC0" and detail["creator"] == "Pat"
    thumb = client.get(f"/api/library/images/{shas['ai']}/thumb")
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/library/images/{shas['ai']}/file").headers["content-type"] == "image/png"


def test_traversal_and_unknown_ids_are_404(world):
    app, client, _shas = world
    signed_in(app, client)
    for bad in ("..%2F..%2Fsecret.txt", "../secret.txt", "%2e%2e%2f%2e%2e%2fetc%2fpasswd", "0" * 64, "A" * 64, "abc"):
        for suffix in ("", "/thumb", "/file"):
            assert client.get(f"/api/library/images/{bad}{suffix}").status_code in (404, 405), bad


def test_page_renders_with_nav_link(world):
    app, client, _shas = world
    signed_in(app, client)
    page = client.get("/library/images")
    assert page.status_code == 200 and "imgGrid" in page.text and 'href="/library/images"' in page.text
