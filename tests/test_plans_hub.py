"""Tests for the read-only All Plans UI (/plans) and API (/api/plans)."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tubeforge.api.plans_hub import discover_plans, register_plans_routes


def _make_client() -> TestClient:
    app = FastAPI()
    register_plans_routes(app)
    return TestClient(app)


def test_discover_plans_includes_dsa_series_and_ep11_and_excludes_archive():
    items = discover_plans()
    paths = {item["path"] for item in items}
    assert "docs/dsa-ai-era-series-plan.md" in paths
    assert "config/series/mahabharata/ep11.json" in paths
    assert not any(p.startswith("docs/archive/") for p in paths)


def test_plans_api_list_filter_detail_and_404():
    client = _make_client()
    r = client.get("/api/plans")
    assert r.status_code == 200
    body = r.json()
    assert body["counts"]["total"] >= 10
    assert body["counts"]["series"] >= 2
    assert body["counts"]["episode"] >= 1

    # Search for DSA plan
    r_dsa = client.get("/api/plans", params={"q": "DSA", "category": "series"})
    assert r_dsa.status_code == 200
    items = r_dsa.json()["items"]
    assert any(i["path"] == "docs/dsa-ai-era-series-plan.md" for i in items)

    # Fetch full detail by server-generated id
    dsa_id = next(i["id"] for i in items if i["path"] == "docs/dsa-ai-era-series-plan.md")
    r_det = client.get(f"/api/plans/{dsa_id}")
    assert r_det.status_code == 200
    assert "Module 1" in r_det.json()["content"]

    # Unknown / traversal id rejected cleanly
    assert client.get("/api/plans/not-a-real-plan").status_code == 404


def test_plans_html_page_renders_shell_and_controls():
    client = _make_client()
    r = client.get("/plans")
    assert r.status_code == 200
    html = r.text
    assert "All plans" in html
    assert 'id="plansGrid"' in html
    assert 'id="planDialog"' in html
    assert 'aria-current="page"' in html


def test_discover_plans_reads_real_saved_batch_plans_and_surfaces_errors(tmp_path):
    from datetime import UTC, datetime
    import json
    from types import SimpleNamespace
    from tubeforge.core.config import DatabaseConfig
    from tubeforge.db.models import Base, TopicRecord
    from tubeforge.db.session import create_database

    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'plans.db'}"))
    Base.metadata.create_all(db.engine)
    now = datetime.now(UTC)
    with db.session_factory() as session:
        session.add(TopicRecord(
            id="batch-demo-001",
            account_id=None,
            title="Demo Batch Short",
            notes="A saved batch short concept",
            status="ready",
            options_json=json.dumps({
                "batch_plan_id": "week-01",
                "batch_plan": {"id": "demo-001", "title": "Demo Batch Short", "concept": "Saved in DB"},
            }),
            created_at=now,
            updated_at=now,
        ))
        session.commit()

    runtime = SimpleNamespace(database=db)
    items = discover_plans(runtime=runtime)
    batch_items = [i for i in items if i["category"] == "batch"]
    assert len(batch_items) == 1
    assert batch_items[0]["title"] == "Demo Batch Short"
    assert batch_items[0]["path"] == "db:batch_plans/week-01/demo-001"
    db.dispose()

    # Retrieval failure is surfaced via safe user-facing warning (never leaking raw DB exception)
    broken_runtime = SimpleNamespace(database=SimpleNamespace(session_factory=lambda: (_ for _ in ()).throw(RuntimeError("secret_db_path_down"))))
    app_broken = FastAPI()
    register_plans_routes(app_broken, broken_runtime)
    c_broken = TestClient(app_broken)
    resp = c_broken.get("/api/plans")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["warnings"]) == 1
    assert "secret_db_path_down" not in body["warnings"][0]
    assert "Saved batch plans could not be loaded" in body["warnings"][0]
    assert 'id="plansWarn"' in c_broken.get("/plans").text

