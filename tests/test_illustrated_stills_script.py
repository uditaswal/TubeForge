"""scripts/illustrated_stills.py: budget rules and listing, with an injected provider (no codex, no network)."""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("illustrated_stills", Path(__file__).parents[1] / "scripts" / "illustrated_stills.py")
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)
EXAMPLE = Path(__file__).with_name("fixtures") / "illustrated_example.json"


class FakeProvider:
    def __init__(self): self.calls = []
    def get(self, request, folder):
        self.calls.append(request.id)
        path = folder / request.filename
        path.write_bytes(b"x" * 2000)
        return path


@pytest.fixture
def world(tmp_path):
    plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    plan["sources"] = []
    for scene in plan["scenes"]:
        scene["source_ids"] = []
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps({"plan": plan}))
    db = tmp_path / "t.db"
    con = sqlite3.connect(db)
    con.execute("create table pipeline_jobs (id text, request_json text, state text, created_at text)")
    con.execute("create table approvals (job_id text, gate text, status text)")
    con.execute("create table artifacts (id integer primary key, job_id text, name text, path text)")
    for job_id, version, approved in [("j1", tool.ILLUSTRATED_PROMPT, True), ("j2", tool.ILLUSTRATED_PROMPT, False), ("j3", "m6-content-v8", True)]:
        con.execute("insert into pipeline_jobs values (?,?,?,?)", (job_id, json.dumps({"prompt_version": version}), "kahani_rendering", "2026"))
        con.execute("insert into artifacts (job_id, name, path) values (?,?,?)", (job_id, "kahani_plan", str(plan_file)))
        if approved:
            con.execute("insert into approvals values (?,?,?)", (job_id, "script", "approved"))
    con.commit(); con.close()
    root = tmp_path / "stills"
    return db, root


def test_list_shows_only_approved_illustrated_jobs_with_incomplete_pictures(world):
    db, root = world
    (root / "j1").mkdir(parents=True)
    (root / "j1" / "scene01.png").write_bytes(b"x" * 2000)
    jobs = tool.waiting_jobs(db, root)
    assert [j["job_id"] for j in jobs] == ["j1"] and jobs[0]["needed"] == 7 and jobs[0]["ready"] == 1
    assert tool.main(["--list", "--db", str(db), "--stills-root", str(root)]) == 0


def test_run_refuses_without_budget_and_tells_the_exact_need(world):
    db, root = world
    jobs, lines, provider = tool.waiting_jobs(db, root), [], FakeProvider()
    assert tool.run(jobs, root, root / "budget.json", provider, out=lines.append) == 0
    assert provider.calls == [] and "8 image(s) needed" in lines[0] and "--approve-images 8" in lines[0]
    tool.write_budget(root / "budget.json", {"approved_images": 10, "used": 5})
    lines.clear()
    assert tool.run(jobs, root, root / "budget.json", provider, out=lines.append) == 0 and provider.calls == []     # 5 left < 8


def test_run_stays_within_budget_records_each_image_and_resumes(world):
    db, root = world
    budget = root / "budget.json"
    tool.write_budget(budget, {"approved_images": 8, "used": 0})
    provider, lines = FakeProvider(), []
    assert tool.run(tool.waiting_jobs(db, root), root, budget, provider, out=lines.append) == 8
    assert len(lines) == 8 and tool.read_budget(budget) == {"approved_images": 8, "used": 8}
    assert tool.waiting_jobs(db, root) == []
    assert tool.run([], root, budget, provider, out=lines.append) == 0       # idempotent


def test_approve_images_only_raises_and_prints_totals(world, capsys):
    db, root = world
    args = ["--db", str(db), "--stills-root", str(root)]
    assert tool.main(["--approve-images", "5", *args]) == 0
    assert "approved 5, used 0" in capsys.readouterr().out
    tool.write_budget(root / "budget.json", {"approved_images": 5, "used": 2})
    tool.main(["--approve-images", "3", *args])
    assert tool.read_budget(root / "budget.json") == {"approved_images": 5, "used": 2}     # never lowered
    assert tool.read_budget(root / "missing.json") == {"approved_images": 0, "used": 0}
