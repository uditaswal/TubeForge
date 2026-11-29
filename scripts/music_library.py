#!/usr/bin/env python3
"""The music library: scan and tag, standard names, suggest a track for a story, add it to a clip.

    scripts/music_library.py scan    --root data/music [--reanalyze]          measure every track, write data/music/library.json
    scripts/music_library.py rename  --root data/music [--apply]             standard file names (dry run unless --apply)
    scripts/music_library.py list    --root data/music
    scripts/music_library.py suggest --root data/music --story "Krishna leela" [--mood calm] [--seconds 70] [--no-murky]
    scripts/music_library.py add     --root data/music --clip in.mp4 --track <id> --out out.mp4 [--music-db -9] [--start 0]

Rights tiers (1 free licence, 2 free download unverified, 3 murky: Star Plus) decide priority; see src/tubeforge/music_library/catalog.py.
Run through scripts/with_disk_tmp.sh: analysis decodes each track.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.music_library import analysis, catalog, mix  # noqa: E402

AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def operator_records(root: Path) -> dict[str, dict]:
    """Codex's intake catalogs (filename tags, rights statements, source URLs) keyed by file SHA-256."""
    out: dict[str, dict] = {}
    for path in root.rglob("*catalog*.json"):
        if path.name == "library.json":
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows = data.get("tracks") if isinstance(data, dict) else data
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and row.get("sha256"):
                out[row["sha256"]] = {**row, "_catalog": path.name}
    return out


def cmd_scan(args) -> int:
    root = args.root.resolve()
    library = root / "library.json"
    known = {t.sha256: t for t in catalog.load(library)} if library.exists() and not args.reanalyze else {}
    extra = operator_records(root)
    tracks, seen, duplicates = [], {}, []
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO)
    for number, path in enumerate(files, 1):
        digest = sha256(path)
        rel = str(path.relative_to(root))
        if digest in seen:                      # byte-identical copy: one record, the extra file is only listed
            duplicates.append({"file": rel, "duplicate_of": seen[digest]})
            print(f"[{number}/{len(files)}] duplicate of {seen[digest]}: {path.name[:70]}", flush=True)
            continue
        seen[digest] = rel
        info = extra.get(digest, {})
        if digest in known:
            track = known[digest]
            track.file = rel
        else:
            hints = catalog.hints_from_name(info.get("file") or path.stem)
            features = analysis.analyze(analysis.decode(path))
            source, tier, note, credit = catalog.source_of(path.name)
            if info.get("_catalog") == "intake-catalog.json":
                source, tier, note, credit = "starplus", 3, "operator reports permission from Star Plus; not independently verified", False
                hints["characters"] = sorted(set(hints["characters"]) | {c for c in info.get("tags", []) if c in catalog.CHARACTERS})
                hints["moods"] = [m for m in dict.fromkeys(hints["moods"] + [t for t in info.get("tags", []) if t in catalog.MOODS])]
            moods, energy, use = catalog.derive(features, hints)
            kind = "sfx" if hints["sfx"] or info.get("kind") == "sfx" else "music"
            track = catalog.Track(
                id=digest[:6], file=rel, original_name=path.name, title=(info.get("title") or Path(path.name).stem.replace("_", " ")), source=source, tier=tier,
                rights_note=note, kind=kind, duration=round(features.duration, 3), sha256=digest, moods=moods, characters=hints["characters"],
                instruments=hints["instruments"], genres=hints["genres"], energy=energy, tempo_bpm=round(features.tempo_bpm, 1), key=features.key, mode=features.mode,
                texture=features.texture, arc=features.arc, brightness=features.brightness, use=use, source_url=info.get("source_url", ""),
                attribution_required=credit, features=features.as_dict())
        tracks.append(track)
        print(f"[{number}/{len(files)}] {track.id} {track.source:11} {track.kind:5} {track.energy:6} {','.join(track.moods):22} {track.tempo_bpm:5.0f} bpm  {track.original_name[:60]}", flush=True)
    catalog.assign_energy(tracks)
    catalog.save(library, tracks, root=str(root), duplicates=duplicates)
    print(f"wrote {library} ({len(tracks)} tracks, {len(duplicates)} duplicate file(s))")
    return 0


def update_json(path: Path, mapping: dict[str, str], keys=("file", "path")) -> int:
    """Rewrite file-name references in one of the operator's catalogs; keeps a .bak-rename copy; returns the number of rows changed."""
    if not path.exists():
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("tracks") if isinstance(data, dict) else data
    changed = 0
    for row in rows if isinstance(rows, list) else []:
        for key in keys:
            value = row.get(key) if isinstance(row, dict) else None
            if isinstance(value, str) and Path(value).name in mapping:
                row[key] = str(Path(value).with_name(mapping[Path(value).name])) if "/" in value else mapping[Path(value).name]
                changed += 1
    if changed:
        path.with_suffix(".json.bak-rename").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1 if path.name != "catalog.json" else None) + "\n", encoding="utf-8")
    return changed


def cmd_rename(args) -> int:
    root = args.root.resolve()
    tracks = catalog.load(root / "library.json")
    duplicates = json.loads((root / "library.json").read_text(encoding="utf-8")).get("duplicates", [])
    plan = {}
    for t in tracks:
        new = catalog.standard_filename(t)
        if Path(t.file).name != new:
            plan[t.id] = (t, new)
    names = [Path(t.file).with_name(new).name for t, new in plan.values()] + [Path(t.file).name for t in tracks if t.id not in plan]
    if len(set(names)) != len(names):
        print("name collision: refusing to rename")
        return 2
    for t, new in plan.values():
        print(f"{Path(t.file).name}\n  -> {new}")
    print(f"{len(plan)} of {len(tracks)} files would be renamed")
    if not args.apply:
        return 0
    mapping = {Path(t.file).name: new for t, new in plan.values()}
    clashes = [new for t, new in plan.values() if (root / t.file).with_name(new).exists()]
    if clashes:                                        # never replace an existing file: POSIX rename would silently overwrite it
        print("target name already exists, refusing:", clashes)
        return 2
    rename_map = {}
    for t, new in plan.values():
        old_path = root / t.file
        new_path = old_path.with_name(new)
        old_path.rename(new_path)
        rename_map[t.sha256] = {"old": t.file, "new": str(new_path.relative_to(root))}
        t.file = str(new_path.relative_to(root))
    for number, row in enumerate(duplicates, 1):               # an identical copy keeps a name that says what it is
        old = root / row["file"]
        if old.exists() and not old.name.startswith("duplicate-of-"):
            new = old.with_name(f"duplicate-of-{sha256(root / row['duplicate_of'])[:6]}-{number}{old.suffix.lower()}")
            if new.exists():
                continue
            old.rename(new)
            rename_map[f"duplicate:{row['file']}"] = {"old": row["file"], "new": str(new.relative_to(root))}
            row["file"] = str(new.relative_to(root))
    catalog.save(root / "library.json", tracks, root=str(root), duplicates=duplicates)
    (root / "rename-map.json").write_text(json.dumps(rename_map, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    changed = {p.name: update_json(p, mapping) for p in list(root.rglob("*catalog*.json")) if p.name != "library.json"}
    print("references updated:", changed)
    return 0


def cmd_list(args) -> int:
    tracks = catalog.load(args.root.resolve() / "library.json")
    for t in sorted(tracks, key=lambda t: (t.tier, t.source, t.file)):
        print(f"{t.id} t{t.tier} {t.source:11} {t.kind:5} {t.energy:6} {t.tempo_bpm:5.0f}bpm {t.duration:6.0f}s  {','.join(t.moods):24} {','.join(t.characters):14} {Path(t.file).name}")
    return 0


def cmd_suggest(args) -> int:
    tracks = catalog.load(args.root.resolve() / "library.json")
    inferred = catalog.infer_query(args.story or "")
    moods = list(dict.fromkeys(args.mood + inferred["moods"]))
    character = args.character or inferred["character"]
    result = catalog.suggest(tracks, moods=moods, character=character, energy=args.energy, instruments=args.instrument, seconds=args.seconds,
                             allow_murky=not args.no_murky, limit=args.limit)
    print(f"query: character={character} moods={moods} energy={args.energy} seconds={args.seconds}")
    for row in result:
        print(f"{row['score']:6.1f}  {row['id']} tier{row['tier']} {row['energy']:6} {row['duration']:6.0f}s  {Path(row['file']).name}\n          {', '.join(row['why']) or 'no tag match'}")
    return 0


def cmd_add(args) -> int:
    root = args.root.resolve()
    tracks = {t.id: t for t in catalog.load(root / "library.json")}
    track = root / tracks[args.track].file if args.track in tracks else Path(args.track)
    out = mix.add_music(args.clip, track, args.out, music_db=args.music_db, fade_in=args.fade_in, fade_out=args.fade_out, start=args.start, duck=not args.no_duck)
    print(f"wrote {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, default=Path("data/music"))
    p = sub.add_parser("scan", parents=[common]); p.add_argument("--reanalyze", action="store_true"); p.set_defaults(fn=cmd_scan)
    p = sub.add_parser("rename", parents=[common]); p.add_argument("--apply", action="store_true"); p.set_defaults(fn=cmd_rename)
    p = sub.add_parser("list", parents=[common]); p.set_defaults(fn=cmd_list)
    p = sub.add_parser("suggest", parents=[common]); p.add_argument("--story", default=""); p.add_argument("--mood", action="append", default=[])
    p.add_argument("--character"); p.add_argument("--energy", choices=("low", "medium", "high")); p.add_argument("--instrument", action="append", default=[])
    p.add_argument("--seconds", type=float); p.add_argument("--no-murky", action="store_true"); p.add_argument("--limit", type=int, default=5); p.set_defaults(fn=cmd_suggest)
    p = sub.add_parser("add", parents=[common]); p.add_argument("--clip", type=Path, required=True); p.add_argument("--track", required=True); p.add_argument("--out", type=Path, required=True)
    p.add_argument("--music-db", type=float, default=-9.0); p.add_argument("--start", type=float, default=0.0); p.add_argument("--fade-in", type=float, default=1.5)
    p.add_argument("--fade-out", type=float, default=3.0); p.add_argument("--no-duck", action="store_true"); p.set_defaults(fn=cmd_add)
    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
