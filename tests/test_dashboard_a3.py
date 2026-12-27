"""Date-filtered telemetry and truthful cost reporting for Costs & Timing."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tubeforge.api.telemetry_ui import register_telemetry_routes
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base, ProductionRunRecord
from tubeforge.db.session import create_database
from tubeforge.db.telemetry import TelemetryRepository


def test_range_summary_and_api_report_unknown_costs(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'telemetry.db'}"))
    Base.metadata.create_all(db.engine)
    repo = TelemetryRepository(db.session_factory)

    def run(id, finished, cost, *, pipeline="tech-short", status="completed"):
        step = {"stage": "voice", "duration_s": 60, "started_at": "2026-12-01T10:00:00Z"}
        if cost is not None:
            step.update(estimated_cost_usd=cost, cost_basis="estimate")
        repo.upsert_run({"id": id, "slug": id, "pipeline": pipeline, "status": status,
                         "started_at": "2026-12-01T10:00:00Z", "finished_at": finished,
                         "steps": [step]})

    run("first", "2026-12-02T00:00:00Z", 1)
    run("last", "2026-12-03T23:59:59Z", None)
    run("outside", "2026-12-04T00:00:00Z", 10)
    run("other", "2026-12-03T12:00:00Z", 2, pipeline="series")
    run("failed", "2026-12-03T12:00:00Z", 0, status="failed")

    app = FastAPI()
    register_telemetry_routes(app, SimpleNamespace(database=db))
    client = TestClient(app)
    query = "start=2026-12-02&end=2026-12-03&pipeline=tech-short"
    summary = client.get("/api/telemetry/summary?" + query).json()
    assert summary["total_runs"] == 3
    assert summary["completed_runs"] == 2
    assert summary["daily_videos"] == [{"date": "2026-12-02", "count": 1}, {"date": "2026-12-03", "count": 1}]
    assert summary["total_cost_usd"] is None
    assert summary["known_cost_usd"] == 1
    assert summary["unknown_cost_runs"] == 1
    assert summary["cost_per_video_usd"] is None
    assert summary["time_per_video_s"] == 60
    runs = client.get("/api/telemetry/runs?" + query).json()["runs"]
    assert {r["id"] for r in runs} == {"first", "last", "failed"}
    assert next(r for r in runs if r["id"] == "last")["total_cost_usd"] is None
    assert next(r for r in runs if r["id"] == "failed")["total_cost_usd"] == 0
    assert client.get("/api/telemetry/summary?start=2026-12-04&end=2026-12-03").status_code == 422
    assert client.get("/api/telemetry/runs?start=2026-12-03").status_code == 422
    html = client.get("/telemetry").text
    assert all(label in html for label in ("Today", "Last 7 days", "Last 30 days", "Custom", "Daily video counts", "not recorded"))
    db.dispose()


def test_summary_is_not_limited_to_recent_500(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'many.db'}"))
    Base.metadata.create_all(db.engine)
    stamp = datetime(2026, 12, 2, tzinfo=timezone.utc)
    with db.session_factory() as session:
        session.add_all([ProductionRunRecord(id=str(i), slug=str(i), title="", pipeline="tech-short",
                                             host="local", status="completed", started_at=stamp,
                                             finished_at=stamp, meta_json="{}") for i in range(501)])
        session.commit()
    summary = TelemetryRepository(db.session_factory).summary(start=date(2026, 12, 2), end=date(2026, 12, 2))
    assert summary["completed_runs"] == 501
    assert summary["daily_videos"] == [{"date": "2026-12-02", "count": 501}]
    assert summary["total_cost_usd"] is None
    db.dispose()


def test_library_videos_count_every_finished_video_once(tmp_path):
    """Costs & Timing counts all saved finals, not only the runs that recorded telemetry."""
    from datetime import date

    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from tubeforge.db.telemetry import TelemetryRepository

    engine = create_engine(f"sqlite:///{tmp_path / 'a.db'}")
    evidence = tmp_path / "evidence.json"
    evidence.write_text('{"attempts": [{"total_cost_usd": 0.2}, {"total_cost_usd": 0.05}]}')
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE artifacts (job_id TEXT, name TEXT, path TEXT, created_at TEXT)"))
        connection.execute(text("CREATE TABLE pipeline_jobs (id TEXT, request_json TEXT)"))
        connection.execute(text("CREATE TABLE production_runs (job_id TEXT, total_cost_usd REAL)"))
        connection.execute(text("INSERT INTO pipeline_jobs VALUES ('a', :r)"), {"r": '{"topic": "Queues"}'})
        connection.execute(text("INSERT INTO artifacts VALUES ('a', 'content_generation_evidence', :p, '2026-12-02')"),
                           {"p": str(evidence)})
        for job, name, path, day in (("a", "final", "a.mp4", "2026-12-02"), ("a", "final", "a2.mp4", "2026-12-05"),
                                     ("b", "preview", "b.mp4", "2026-12-02"), ("c", "final", "c.mp4", "2026-11-01")):
            connection.execute(text("INSERT INTO artifacts VALUES (:j, :n, :p, :d)"),
                               {"j": job, "n": name, "p": path, "d": day + " 10:00:00"})
    found = TelemetryRepository(sessionmaker(engine)).library_videos(start=date(2026, 12, 1), end=date(2026, 12, 31))
    assert found == {"total": 1, "daily": [{"date": "2026-12-02", "count": 1}], "costed": 1, "recorded_cost_usd": 0.25,
                     "videos": [{"job_id": "a", "date": "2026-12-02", "title": "Queues", "cost_usd": 0.25,
                                 "basis": "writer calls only"}]}
