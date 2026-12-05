#!/usr/bin/env python3
"""Host-side picture maker for Illustrated Cuts jobs (run on the host, where `codex` exists; the worker container has none).

    python scripts/illustrated_stills.py --list
    python scripts/illustrated_stills.py --approve-images 12      # the operator's budget: raises the approved count
    nice -n 10 python scripts/illustrated_stills.py --run [--job <id>]

A job waits ('waiting for pictures') until data/illustrated-stills/<job id>/ holds sceneNN.png for every scene. `--list` shows the
jobs whose script is approved and whose pictures are incomplete, with the number of images each still needs (read-only database
access). `--run` draws the missing ones, one at a time through the Codex image provider, and never beyond the operator-approved
budget in data/illustrated-stills/budget.json ({"approved_images": N, "used": M}). Only `--approve-images N` raises the approved
count. Existing files are skipped, so a run can be repeated or resumed.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

ILLUSTRATED_PROMPT = "m6-content-illustrated-v1"
TERMINAL = {"cancelled", "failed_exhausted", "published", "final_ready", "failed_validation"}


def read_budget(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"approved_images": max(int(data.get("approved_images", 0)), 0), "used": max(int(data.get("used", 0)), 0)}
    except (OSError, ValueError, TypeError):
        return {"approved_images": 0, "used": 0}


def write_budget(path: Path, budget: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(budget, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def waiting_jobs(db: Path, stills_root: Path) -> list[dict]:
    """Illustrated jobs with an approved script and incomplete pictures: [{job_id, title, needed, ready, missing: [ImageRequest]}]."""
    from tubeforge.pipeline.illustrated_local import stills_status
    from tubeforge.rendering.illustrated import stills
    from tubeforge.rendering.illustrated.schema import IllustratedPlan

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("select id, request_json, state from pipeline_jobs order by created_at").fetchall()
        out = []
        for job_id, request_json, state in rows:
            try:
                request = json.loads(request_json)
            except ValueError:
                continue
            if request.get("prompt_version") != ILLUSTRATED_PROMPT or state in TERMINAL:
                continue
            approved = con.execute("select 1 from approvals where job_id=? and gate='script' and status='approved' limit 1", (job_id,)).fetchone()
            artifact = con.execute("select path from artifacts where job_id=? and name='kahani_plan' order by id desc limit 1", (job_id,)).fetchone()
            if not approved or not artifact:
                continue
            try:
                plan = IllustratedPlan.model_validate(json.loads(Path(artifact[0]).read_text(encoding="utf-8"))["plan"])
            except (OSError, ValueError, KeyError):
                continue
            status = stills_status(stills_root, job_id, len(plan.scenes))
            if status["ready"] >= status["needed"]:
                continue
            have = {p.stem for p in (stills_root / job_id).glob("scene*") if p.is_file() and p.stat().st_size > 1024} if (stills_root / job_id).is_dir() else set()
            missing = [r for r in stills.scene_requests(plan) if r.id not in have]
            out.append({"job_id": job_id, "title": plan.title, "needed": len(missing), "ready": status["ready"], "scenes": status["needed"],
                        "missing": missing})
        return out
    finally:
        con.close()


def run(jobs: list[dict], stills_root: Path, budget_path: Path, provider, out=print) -> int:
    """Draw every missing picture, one at a time, within the approved budget. Returns the number made."""
    need = sum(j["needed"] for j in jobs)
    budget = read_budget(budget_path)
    left = budget["approved_images"] - budget["used"]
    if need == 0:
        out("nothing to draw: every approved job has its pictures")
        return 0
    if left < need:
        out(f"refusing to start: {need} image(s) needed, budget allows {max(left, 0)} (approved {budget['approved_images']}, used {budget['used']}). "
            f"Approve more with: python scripts/illustrated_stills.py --approve-images {budget['approved_images'] + need - max(left, 0)}")
        return 0
    made = 0
    for job in jobs:
        folder = stills_root / job["job_id"]
        folder.mkdir(parents=True, exist_ok=True)
        for request in job["missing"]:
            if budget["approved_images"] - budget["used"] < 1:
                out("budget reached; stopping")
                return made
            path = provider.get(request, folder)
            if getattr(provider, "last_reused", False):      # copied from the image library: nothing was generated or billed
                made += 1
                out(f"{job['job_id']} {request.id} -> {path.name} (reused from the image library, no generation)")
                continue
            budget["used"] += 1
            write_budget(budget_path, budget)       # recorded after every image
            made += 1
            out(f"{job['job_id']} {request.id} -> {path.name} (budget used {budget['used']} of {budget['approved_images']})")
    return made


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--approve-images", type=int, default=None, metavar="N", help="raise the approved image count to N (never lowers it)")
    ap.add_argument("--job", default=None, help="only this job id")
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "tubeforge.db")
    ap.add_argument("--stills-root", type=Path, default=ROOT / "data" / "illustrated-stills")
    ap.add_argument("--codex", default="codex")
    a = ap.parse_args(argv)
    budget_path = a.stills_root / "budget.json"
    if a.approve_images is not None:
        budget = read_budget(budget_path)
        budget["approved_images"] = max(budget["approved_images"], a.approve_images)
        write_budget(budget_path, budget)
        print(f"image budget: approved {budget['approved_images']}, used {budget['used']}, remaining {budget['approved_images'] - budget['used']}")
        if not (a.list or a.run):
            return 0
    if not (a.list or a.run):
        ap.print_help()
        return 2
    jobs = [j for j in waiting_jobs(a.db, a.stills_root) if a.job in (None, j["job_id"])]
    if a.list:
        total = sum(j["needed"] for j in jobs)
        for j in jobs:
            print(f"{j['job_id']}  {j['title']!r}: needs {j['needed']} image(s) ({j['ready']} of {j['scenes']} ready)")
        budget = read_budget(budget_path)
        print(f"total needed {total}; budget approved {budget['approved_images']}, used {budget['used']}")
    if a.run:
        from tubeforge.docu import images
        provider = images.CatalogedProvider(images.CodexImageProvider(codex=a.codex, max_images=max(sum(j["needed"] for j in jobs), 1)))
        run(jobs, a.stills_root, budget_path, provider)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
