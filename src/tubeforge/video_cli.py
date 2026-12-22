"""Packaged unified CLI for creating, validating, rendering, and QA-ing TubeForge videos.

Works identically whether invoked via an installed wheel (`tubeforge video ...` / `python -m tubeforge.cli video ...`)
or from a repository checkout (`scripts/video_cli.py ...`).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    cwd = Path.cwd().resolve()
    if (cwd / "scripts" / "series" / "episode_spec.py").is_file() and (cwd / "config").is_dir():
        return cwd
    here = Path(__file__).resolve()
    if len(here.parents) >= 3 and here.parents[1].name == "src" and (here.parents[2] / "scripts" / "series" / "episode_spec.py").is_file():
        return here.parents[2]
    return cwd


def _default_bible() -> Path:
    return _repo_root() / "config" / "mahabharata-art-style.json"


# ───────────────────────────── scaffold ─────────────────────────────
def scaffold_episode(series: str, episode_num: int, title: str, source: str, out_dir: Path) -> Path:
    """Create a valid, rulebook-compliant episode.json skeleton with zero hand-typed boilerplate."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "stills").mkdir(exist_ok=True)
    (out_dir / "clips").mkdir(exist_ok=True)
    spec_path = out_dir / "episode.json"
    if spec_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing {spec_path}")
    spec = {
        "series": series,
        "episode": episode_num,
        "title": title,
        "source": source or "TODO: cite exact public-domain edition and section numbers",
        "thumbnail": {
            "headline_devanagari": "शीर्षक यहाँ",
            "headline_roman": "Short Hook",
            "still_id": "s1",
        },
        "lines": [
            "यहाँ हुक की पहली पंक्ति लिखें।",
            "यहाँ मुख्य घटना और निष्कर्ष लिखें। नेक्स्ट पार्ट में देखें।",
        ],
        "captions": [
            ["Yahan hook ki pehli|pankti likhen."],
            ["Yahan mukhya ghatna|likhen.", "Next part mein dekhe."],
        ],
        "stills": [
            {
                "id": "s1",
                "lines": [0],
                "prompt": "{bhishma} standing in a palace courtyard at dusk, dramatic torchlight, wide shot, tall vertical 9:16 portrait composition",
            },
            {
                "id": "s2",
                "lines": [1],
                "prompt": "{satyavati_queen} speaking calmly in a royal court hall, warm oil lamps, dignified and composed, tall vertical 9:16 portrait composition",
            },
        ],
        "overlays": [
            {
                "line": 0,
                "kind": "citation",
                "title": "ADI PARVA · SEC. TBD",
                "subtitle": "Ganguli translation",
            }
        ],
        "voice_directions": [
            {"line": 0, "style": "solemn, intriguing storyteller", "rate": 1.0, "pause_after_s": 0.8},
            {"line": 1, "style": "warm, dramatic reveal", "rate": 1.0, "pause_after_s": 0.5},
        ],
        "music": {
            "bed": {"licensed": "nu-flute"},
            "climax": {"licensed": "big-drumming"},
            "end_theme": {"licensed": "the-curtain-rises"},
        },
        "cues": [
            {"line": 0, "kind": "silence"},
            {"line": 1, "kind": "riser"},
        ],
        "voice": "hi-IN-Chirp3-HD-Enceladus",
    }
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return spec_path


# ───────────────────────────── validate ─────────────────────────────
def _require_series_checkout() -> Path:
    root = _repo_root()
    if not (root / "scripts" / "series" / "episode_spec.py").is_file():
        raise RuntimeError(
            "Series commands (validate, render) require running from a TubeForge repository checkout containing scripts/series/. "
            "Standalone installed-wheel commands are `tubeforge video scaffold` and `tubeforge video qa`."
        )
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


def validate_episode(
    ep_path: Path,
    *,
    bible_path: Path | None = None,
    strict_continuity: bool = False,
    require_assets: bool = False,
    allow_invalid_music: bool = False,
) -> dict[str, Any]:
    """Validate spec schema, music licences, character tokens, prop continuity, and media readiness."""
    _require_series_checkout()
    from scripts.series.episode_spec import load_episode
    from scripts.series.make_stills import check_continuity, make_requests, reference_images_for

    bible_file = bible_path or _default_bible()
    report: dict[str, Any] = {
        "ok": True, "render_ready": True, "errors": [], "warnings": [],
        "assets": {}, "continuity": [], "reference_sheets": {},
    }
    try:
        ep = load_episode(ep_path, allow_invalid_licensed=allow_invalid_music)
    except ValueError as exc:
        report["ok"] = False
        report["render_ready"] = False
        report["errors"].append(f"spec: {exc}")
        return report

    bible = json.loads(bible_file.read_text(encoding="utf-8"))
    try:
        make_requests(ep.data["stills"], bible)
    except ValueError as exc:
        report["ok"] = False
        report["render_ready"] = False
        report["errors"].append(f"art-bible: {exc}")

    issues = check_continuity(ep.data["stills"], bible)
    report["continuity"] = issues
    for issue in issues:
        msg = f"[{issue['still_id']}] ({issue['rule_id']}): {issue['message']}"
        if strict_continuity:
            report["ok"] = False
            report["errors"].append(f"continuity: {msg}")
        else:
            report["warnings"].append(f"continuity: {msg}")

    stills_status = {}
    missing_media: list[str] = []
    # Check resolved music slots: --allow-invalid-music lets spec-only validation proceed but is NOT render_ready.
    for slot in ("bed", "climax", "end_theme"):
        if not ep.music.get(slot):
            report["render_ready"] = False
            report["warnings"].append(f"music: unresolved licensed track in slot '{slot}'")
    # run_episode.py requires every still image (stills + thumbnail stages) AND every configured video_clip.
    for still in ep.data["stills"]:
        sid = still["id"]
        has_still = (ep.directory / "stills" / f"{sid}.png").is_file()
        clip_rel = still.get("video_clip")
        has_clip = bool(clip_rel and (ep.directory / clip_rel).is_file())
        stills_status[sid] = {"still_present": has_still, "video_clip": clip_rel, "video_clip_present": has_clip}
        if not has_still:
            missing_media.append(f"missing still stills/{sid}.png")
        if clip_rel and not has_clip:
            missing_media.append(f"missing video_clip {clip_rel} for {sid}")
        refs = reference_images_for(still, bible)
        if refs:
            report["reference_sheets"][sid] = {k: str(v) for k, v in refs.items()}

    if missing_media:
        report["render_ready"] = False
        for msg in missing_media:
            if require_assets:
                report["ok"] = False
                report["errors"].append(f"asset: {msg}")
            else:
                report["warnings"].append(f"asset: {msg}")

    report["assets"] = {
        "stills": stills_status,
        "overlays_count": len(ep.data.get("overlays", [])),
        "voice_directions_count": len(ep.data.get("voice_directions", [])),
        "hybrid_video_clips": sum(1 for s in ep.data["stills"] if s.get("video_clip")),
    }
    if not ep.data.get("overlays"):
        report["warnings"].append("anti-slop: no editorial overlays (citation/term_card/lineage) configured")
    if report["assets"]["hybrid_video_clips"] == 0:
        report["warnings"].append("anti-slop: no Veo/Flow video_clip hero shots configured (still-only render)")
    return report


# ───────────────────────────── comprehensive QA ─────────────────────────────
def _parse_loudnorm(stderr: str) -> dict[str, float | None]:
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, re.DOTALL)
    if not match:
        return {"integrated_lufs": None, "true_peak_dbtp": None, "lra": None}
    data = json.loads(match.group(0))
    def _num(key: str) -> float | None:
        try:
            v = float(data[key])
            return v if math.isfinite(v) else None
        except (KeyError, TypeError, ValueError):
            return None
    return {"integrated_lufs": _num("input_i"), "true_peak_dbtp": _num("input_tp"), "lra": _num("input_lra")}


def audit_video(target: Path, *, contact_out: Path | None = None) -> dict[str, Any]:
    """Run all technical QA checks + contact sheet generation in a single call."""
    video = target / "final.mp4" if target.is_dir() else target
    if not video.is_file():
        raise FileNotFoundError(f"Video not found: {video}")

    probe_raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
        capture_output=True, text=True, check=True,
    )
    probe = json.loads(probe_raw.stdout)
    streams = probe.get("streams", [])
    vstream = next((s for s in streams if s.get("codec_type") == "video"), {})
    astream = next((s for s in streams if s.get("codec_type") == "audio"), {})
    fps = float(Fraction(vstream.get("avg_frame_rate", "0/1"))) if vstream.get("avg_frame_rate") not in (None, "0/0") else 0.0
    duration = float(probe.get("format", {}).get("duration", 0.0))
    width, height = int(vstream.get("width", 0)), int(vstream.get("height", 0))
    sample_rate = int(astream.get("sample_rate", 0)) if astream.get("sample_rate") else 0
    channels = int(astream.get("channels", 0)) if astream.get("channels") else 0

    loud_proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    loud = _parse_loudnorm(loud_proc.stderr)

    anom_proc = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostats", "-i", str(video),
            "-vf", "blackdetect=d=0.1:pix_th=0.10,freezedetect=n=-60dB:d=3",
            "-af", "silencedetect=noise=-40dB:d=0.8",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, check=True,
    )
    black_hits = len(re.findall(r"black_start:", anom_proc.stderr))
    freeze_hits = len(re.findall(r"freeze_start:", anom_proc.stderr))
    silence_hits = len(re.findall(r"silence_start:", anom_proc.stderr))

    contact_path = contact_out or (video.parent / "qa" / "contact_audit.png")
    contact_path.parent.mkdir(parents=True, exist_ok=True)
    fps_sample = f"12/{max(duration, 1.0):.3f}"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-v", "error", "-y", "-i", str(video),
            "-vf", f"fps={fps_sample},scale=270:480:force_original_aspect_ratio=decrease,tile=6x2",
            "-frames:v", "1", str(contact_path),
        ],
        check=True,
    )

    lufs, peak = loud["integrated_lufs"], loud["true_peak_dbtp"]
    gates = {
        "resolution": {"status": "PASS" if (width, height) == (1080, 1920) else "FAIL", "detail": f"{width}x{height}"},
        "frame_rate": {
            "status": "PASS" if abs(fps - 30.0) < 0.1 else ("WARN" if abs(fps - 24.0) < 0.1 else "FAIL"),
            "detail": round(fps, 2),
        },
        "duration": {"status": "PASS" if 25.0 <= duration <= 120.0 else "FAIL", "detail": round(duration, 2)},
        "audio_spec": {
            "status": "PASS" if astream.get("codec_name") == "aac" and sample_rate >= 48000 else (
                "WARN" if astream.get("codec_name") == "aac" else "FAIL"
            ),
            "detail": f"{astream.get('codec_name')} {sample_rate}Hz {channels}ch",
        },
        "loudness": {
            "status": "PASS" if (lufs is not None and peak is not None and -15.0 <= lufs <= -13.0 and peak <= -1.5) else "FAIL",
            "detail": loud,
        },
        "anomalies": {
            "status": "FAIL" if black_hits > 0 else ("WARN" if (freeze_hits > 0 or silence_hits > 0) else "PASS"),
            "detail": {"black": black_hits, "freeze_3s": freeze_hits, "silence_0_8s": silence_hits},
        },
        "contact_sheet": {"status": "PASS" if contact_path.is_file() else "FAIL", "detail": str(contact_path)},
    }
    overall = "FAIL" if any(g["status"] == "FAIL" for g in gates.values()) else (
        "WARN" if any(g["status"] == "WARN" for g in gates.values()) else "PASS"
    )
    return {"video": str(video), "status": overall, "gates": gates}


def _format_qa_markdown(report: dict[str, Any]) -> str:
    lines = [f"### QA Report: `{report['video']}` — **{report['status']}**", "", "| Gate | Status | Detail |", "| --- | --- | --- |"]
    for name, info in report["gates"].items():
        lines.append(f"| {name} | **{info['status']}** | `{info['detail']}` |")
    return "\n".join(lines)


# ───────────────────────────── CLI parser ─────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tubeforge video", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)

    sc = sub.add_parser("scaffold", help="create a rulebook-compliant episode.json skeleton")
    sc.add_argument("series")
    sc.add_argument("episode", type=int)
    sc.add_argument("--title", required=True)
    sc.add_argument("--source", default="")
    sc.add_argument("--out", type=Path, required=True)

    val = sub.add_parser("validate", help="(checkout only) validate spec, music licences, continuity, and render readiness")
    val.add_argument("episode", type=Path)
    val.add_argument("--bible", type=Path, default=None)
    val.add_argument("--strict-continuity", action="store_true")
    val.add_argument("--require-assets", action="store_true", help="fail validation if any required still or video_clip is missing")
    val.add_argument("--allow-invalid-music", action="store_true", help="allow unresolved licensed track IDs (marks render_ready=False)")
    val.add_argument("--json", action="store_true", dest="as_json")

    ren = sub.add_parser("render", help="(checkout only) run the shared episode pipeline from the CLI")
    ren.add_argument("episode", type=Path)
    ren.add_argument("--from", dest="start", default="voice")
    ren.add_argument("--redo", action="append", default=[])
    ren.add_argument("--provider", choices=("chirp", "gemini", "kokoro", "synthetic"), default="chirp")
    ren.add_argument("--fps", type=int, default=30, choices=(24, 30))
    ren.add_argument("--max-chars", type=int, default=0)
    ren.add_argument("--max-images", type=int, default=0)
    ren.add_argument("--classic", action="store_true")
    ren.add_argument("--plan", action="store_true")
    ren.add_argument("--finish", action="store_true", help="also run finish_episode (music2 mux + package + QA)")

    qa = sub.add_parser("qa", help="one-command technical QA + 6x2 contact sheet")
    qa.add_argument("target", type=Path, help="path to final.mp4 or episode directory")
    qa.add_argument("--contact-out", type=Path)
    qa.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.action == "scaffold":
        path = scaffold_episode(args.series, args.episode, args.title, args.source, args.out)
        print(f"Scaffolded episode spec: {path}")
        return 0
    if args.action == "validate":
        try:
            rep = validate_episode(
                args.episode,
                bible_path=args.bible,
                strict_continuity=args.strict_continuity,
                require_assets=args.require_assets,
                allow_invalid_music=args.allow_invalid_music,
            )
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if args.as_json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(f"VALID: {rep['ok']} | render_ready={rep['render_ready']} | errors={len(rep['errors'])} warnings={len(rep['warnings'])}")
            for e in rep["errors"]:
                print(f"  ERROR: {e}")
            for w in rep["warnings"]:
                print(f"  WARN:  {w}")
            print(f"  Assets: {json.dumps(rep['assets'])}")
        return 0 if rep["ok"] else 1
    if args.action == "render":
        try:
            _require_series_checkout()
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        cmd = [
            sys.executable, "-m", "scripts.series.run_episode", str(args.episode),
            "--from", args.start, "--provider", args.provider, "--fps", str(args.fps),
            "--max-chars", str(args.max_chars), "--max-images", str(args.max_images),
        ]
        for step in args.redo:
            cmd += ["--redo", step]
        if args.classic:
            cmd.append("--classic")
        if args.plan:
            cmd.append("--plan")
        rc = subprocess.run(cmd).returncode
        if rc != 0 or args.plan or not args.finish:
            return rc
        return subprocess.run([sys.executable, "-m", "scripts.series.finish_episode", str(args.episode)]).returncode
    if args.action == "qa":
        rep = audit_video(args.target, contact_out=args.contact_out)
        print(json.dumps(rep, indent=2, ensure_ascii=False) if args.as_json else _format_qa_markdown(rep))
        return 0 if rep["status"] != "FAIL" else 1
    return 2
