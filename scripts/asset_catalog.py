#!/usr/bin/env python3
"""Image library CLI: ``PYTHONPATH=src python scripts/asset_catalog.py [--root DIR] <command>``.

Images live once under data/library/images/<sha256[:2]>/<sha256>.<ext> and are indexed in index.sqlite3
(see docs/asset-library.md). Nothing here calls an AI or stock provider.

Subcommands
  add FILE [--source ai|stock|upload] [--provider P] [--model M] [--prompt TEXT] [--search-query Q] [--source-url U]
           [--licence L] [--creator C] [--attribution A] [--tags a,b] [--topic T] [--used-by ID]
      Copy one image into the library (idempotent by sha256; missing metadata on an existing entry is filled in).
  import-dir DIR [--source ai] [--recursive] [--prompt-from manifest|none|FILE.json] [same metadata flags]
      Add every image in DIR. --prompt-from manifest (default) reads a JSON manifest in DIR (manifest.json,
      prompts.json, scenes.json) or its parent, matching file name/stem to a prompt. Prompts are never invented:
      images without a manifest entry are catalogued with no prompt.
  list [--source S] [--limit N]
      One line per image: short sha, source, size, name, prompt excerpt.
  find [TEXT] [--tags a,b] [--source S] [--topic T] [--limit N]
      Same output as list, filtered.
  show SHA_OR_PREFIX
      Full metadata (JSON) and the stored file path.
  prompt-lookup PROMPT [--model M]
      Print the stored image for a prompt already generated (exit 1 when none: it would need generating).
  mark-used SHA_OR_PREFIX WHO
      Record that a job/video id used this image.
  export-json [--output FILE]
      Dump the whole index as JSON (stdout by default).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.assets.image_catalog import IMAGE_EXTENSIONS, SOURCES, ImageCatalog, ImageRecord, prompt_hash  # noqa: E402

META_FLAGS = ("provider", "model", "search_query", "source_url", "licence", "creator", "attribution", "tags", "topic")
MANIFEST_NAMES = ("manifest.json", "prompts.json", "scenes.json")


def meta_from(args) -> dict:
    meta = {key: getattr(args, key) for key in META_FLAGS if getattr(args, key, None)}
    meta["source"] = args.source
    if getattr(args, "used_by", None):
        meta["used_by"] = [args.used_by]
    return meta


def load_prompts(directory: Path, choice: str) -> dict[str, dict]:
    """Map file name and stem -> {prompt, ...} from a manifest. Only what the manifest says; nothing is guessed."""
    if choice == "none":
        return {}
    candidates = [Path(choice)] if choice != "manifest" else [d / n for d in (directory, directory.parent) for n in MANIFEST_NAMES]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text())
        except (OSError, ValueError):
            continue
        found: dict[str, dict] = {}

        def put(key, value):
            if isinstance(value, str) and value.strip():
                value = {"prompt": value}
            if isinstance(value, dict) and isinstance(value.get("prompt"), str) and value["prompt"].strip() and isinstance(key, str):
                found[key] = value
                found[Path(key).stem] = value

        if isinstance(data, dict):
            for key, value in data.items():
                put(key, value)
            for key in ("images", "stills", "scenes"):
                items = data.get(key)
                if isinstance(items, list):
                    data = {**data, "_list": items}
        items = data.get("_list") if isinstance(data, dict) else data
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    name = next((item[k] for k in ("file", "filename", "name", "image", "path", "id") if isinstance(item.get(k), str)), None)
                    if name:
                        put(Path(name).name, item)
        if found:
            return found
    return {}


def short(record: ImageRecord) -> str:
    size = f"{record.width}x{record.height}" if record.width else "?"
    excerpt = (record.prompt or record.search_query or "").replace("\n", " ")[:60]
    return f"{record.sha256[:12]}  {record.source:6} {size:10} {record.original_name or ''}  {excerpt}"


def resolve(catalog: ImageCatalog, key: str) -> ImageRecord:
    matches = [r for r in catalog.find(limit=1000000) if r.sha256.startswith(key.lower())]
    if len(matches) != 1:
        raise SystemExit(f"{'no image' if not matches else 'ambiguous prefix'} matches {key!r}")
    return matches[0]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", help="library root (default data/library/images or TUBEFORGE_IMAGE_LIBRARY)")
    sub = parser.add_subparsers(dest="command", required=True)

    def meta_flags(p):
        p.add_argument("--source", choices=SOURCES, default="upload")
        p.add_argument("--prompt")
        p.add_argument("--used-by")
        for flag in META_FLAGS:
            p.add_argument("--" + flag.replace("_", "-"), dest=flag)

    add = sub.add_parser("add")
    add.add_argument("file")
    meta_flags(add)
    imp = sub.add_parser("import-dir")
    imp.add_argument("directory")
    imp.add_argument("--recursive", action="store_true")
    imp.add_argument("--prompt-from", default="manifest")
    meta_flags(imp)
    imp.set_defaults(source="ai")
    for name in ("list", "find"):
        p = sub.add_parser(name)
        if name == "find":
            p.add_argument("text", nargs="?")
            p.add_argument("--tags")
            p.add_argument("--topic")
        p.add_argument("--source", choices=SOURCES)
        p.add_argument("--limit", type=int, default=200)
    show = sub.add_parser("show")
    show.add_argument("sha")
    lookup = sub.add_parser("prompt-lookup")
    lookup.add_argument("prompt")
    lookup.add_argument("--model")
    used = sub.add_parser("mark-used")
    used.add_argument("sha")
    used.add_argument("who")
    export = sub.add_parser("export-json")
    export.add_argument("--output")
    args = parser.parse_args(argv)
    catalog = ImageCatalog(args.root)

    if args.command == "add":
        meta = meta_from(args)
        if args.prompt:
            meta["prompt"] = args.prompt
        record, created = catalog.add(args.file, meta)
        print(("added " if created else "already present ") + short(record))
    elif args.command == "import-dir":
        directory = Path(args.directory).expanduser()
        if not directory.is_dir():
            raise SystemExit(f"not a directory: {directory}")
        prompts = load_prompts(directory, args.prompt_from)
        files = sorted(p for p in (directory.rglob("*") if args.recursive else directory.iterdir()) if p.suffix.lower() in IMAGE_EXTENSIONS and p.is_file())
        added = existing = with_prompt = 0
        for file in files:
            meta = meta_from(args)
            if args.prompt:
                meta["prompt"] = args.prompt
            entry = prompts.get(file.name) or prompts.get(file.stem)
            if entry:
                meta["prompt"] = entry["prompt"]
                for key in ("provider", "model", "topic", "search_query"):
                    if isinstance(entry.get(key), str) and not meta.get(key):
                        meta[key] = entry[key]
                with_prompt += 1
            record, created = catalog.add(file, meta)
            added += created
            existing += not created
            print(("added   " if created else "present ") + short(record))
        print(f"{len(files)} images: {added} added, {existing} already present, {with_prompt} matched a manifest prompt")
    elif args.command in ("list", "find"):
        records = catalog.find(getattr(args, "text", None), getattr(args, "tags", None), args.source, getattr(args, "topic", None), args.limit)
        for record in records:
            print(short(record))
        print(f"{len(records)} shown, {catalog.count()} in library", file=sys.stderr)
    elif args.command == "show":
        record = resolve(catalog, args.sha)
        print(json.dumps({**record.as_dict(), "file": str(catalog.abs_path(record))}, indent=2, ensure_ascii=False))
    elif args.command == "prompt-lookup":
        record = catalog.get_by_prompt_hash(prompt_hash(args.prompt, args.model))
        if record is None:
            print("no stored image for this prompt; it would need generating", file=sys.stderr)
            return 1
        print(catalog.abs_path(record))
    elif args.command == "mark-used":
        record = resolve(catalog, args.sha)
        catalog.mark_used(record.sha256, args.who)
        print("ok")
    elif args.command == "export-json":
        text = json.dumps(catalog.export_json(), indent=2, ensure_ascii=False)
        if args.output:
            Path(args.output).write_text(text + "\n")
        else:
            print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
