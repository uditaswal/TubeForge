"""Publishing and Settings: sign-in, CSRF, and password on every approval."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings


def test_release_api_needs_sign_in_csrf_and_password(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TUBEFORGE_VIDIQ_SWITCH", str(tmp_path / "switch.json"))
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'ui.db'}"), auth=AuthConfig(enabled=True))
    app = create_app(settings)
    from tubeforge.db.models import Base
    with TestClient(app) as client:
        Base.metadata.create_all(app.state.runtime.database.engine)
        app.state.runtime.auth.create_admin("operator", "a-long-password-1")
        assert client.get("/api/publishing/control").status_code == 401
        assert client.post("/login", json={"username": "operator", "password": "a-long-password-1"}).status_code == 200
        assert client.post("/api/publishing/control/vidiq", json={"enabled": False}).status_code == 403
        headers = {"x-csrf-token": client.cookies["tubeforge_csrf"]}
        assert client.post("/api/publishing/control/vidiq", json={"enabled": False}, headers=headers).status_code == 200
        overview = client.get("/api/publishing/control").json()
        assert overview["vidiq"]["enabled"] is False
        wrong = client.post("/api/publishing/control/abc/approve", headers=headers,
                            json={"platform": "youtube", "digest": "0" * 64, "password": "nope"})
        assert wrong.status_code == 403
        assert client.get("/api/settings/vidiq").json()["enabled"] is False
        redirect = client.get("/release", follow_redirects=False)
        assert redirect.status_code == 307
        assert redirect.headers["location"] == "/#publishing"
        dashboard = client.get("/").text
        assert 'id="releaseControls"' in dashboard
        assert "publishVideo" in dashboard
        assert "/api/publishing/control/" in dashboard
        assert 'Review &amp; release</a>' not in dashboard
        settings_page = client.get("/settings").text
        assert 'id="vidiqSettings"' in settings_page
        assert "/api/settings/vidiq" in settings_page
        assert client.get("/api/publishing/control/missing/video").status_code == 404
        # Automatic release: the password again to turn it on, none to go back to the safe rule.
        from tubeforge.pipeline import release_mode
        monkeypatch.setattr(release_mode, "_path", lambda data_root: tmp_path / "release-mode.json")
        assert 'id="releaseSettings"' in settings_page
        assert client.get("/api/settings/release-mode").json()["mode"] == "password"
        for password in ("", "nope"):
            refused = client.post("/api/settings/release-mode", headers=headers, json={"mode": "auto_after_24h", "password": password})
            assert refused.status_code == 403
        assert not (tmp_path / "release-mode.json").exists()
        on = client.post("/api/settings/release-mode", headers=headers, json={"mode": "auto_after_24h", "password": "a-long-password-1"})
        assert on.json()["mode"] == "auto_after_24h"
        assert client.post("/api/settings/release-mode", headers=headers, json={"mode": "password"}).json()["mode"] == "password"


def test_publishing_review_uses_staged_asset_and_password(tmp_path: Path, monkeypatch) -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import Mock
    from tubeforge.db.models import Base, PublishJobRecord
    import tubeforge.api.publishing_control_ui as ui

    video = tmp_path / "staged.mp4"
    video.write_bytes(b"reviewed staged video")
    preview = Mock(return_value=video)
    approve = Mock(return_value={"id": "post", "state": "queued"})
    service = SimpleNamespace(assets=SimpleNamespace(preview_path=preview), approve=approve)
    monkeypatch.setattr(ui, "build_control", lambda *_: service)
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'review.db'}"), auth=AuthConfig(enabled=True))
    app = create_app(settings)
    with TestClient(app) as client:
        Base.metadata.create_all(app.state.runtime.database.engine)
        app.state.runtime.auth.create_admin("operator", "a-long-password-1")
        now = datetime.now(timezone.utc)
        with app.state.runtime.database.session_factory() as session:
            session.add(PublishJobRecord(id="post", asset_id="asset", source="manual", state="draft", metadata_json="{}", created_at=now, updated_at=now))
            session.commit()
        assert client.get("/api/publishing/control/post/video").status_code == 401
        client.post("/login", json={"username": "operator", "password": "a-long-password-1"})
        response = client.get("/api/publishing/control/post/video")
        assert response.status_code == 200
        assert response.content == b"reviewed staged video"
        assert response.headers["content-type"].startswith("video/mp4")
        preview.assert_called_once_with("asset")
        headers = {"x-csrf-token": client.cookies["tubeforge_csrf"]}
        body = {"platform": "youtube", "digest": "0" * 64, "password": "wrong"}
        assert client.post("/api/publishing/control/post/approve", headers=headers, json=body).status_code == 403
        approve.assert_not_called()
        body["password"] = "a-long-password-1"
        assert client.post("/api/publishing/control/post/approve", headers=headers, json=body).status_code == 200
        approve.assert_called_once_with("post", "youtube", digest="0" * 64, operator="operator")
        preview.side_effect = ValueError("staged video is unavailable or changed")
        assert client.get("/api/publishing/control/post/video").status_code == 409
