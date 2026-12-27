"""Plan and, with explicit authorization, obtain episode illustrations."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from scripts.series.episode_spec import ROOT, load_episode
from tubeforge.assets.image_catalog import ImageCatalog, design_prompt, matching_designs, prompt_hash
from tubeforge.docu.images import CatalogedProvider, CodexImageProvider
from tubeforge.docu.storyboard import ImageRequest

BIBLE = ROOT / 'config/mahabharata-art-style.json'
TOKEN = re.compile(r'\{([A-Za-z][A-Za-z0-9_-]*)\}')


def make_requests(stills, bible):
    result = []
    for still in stills:
        names = list(dict.fromkeys(TOKEN.findall(still['prompt'])))
        unknown = set(names) - bible['characters'].keys()
        if unknown:
            raise ValueError(f'unknown character tokens: {", ".join(sorted(unknown))}')
        def short_name(token):
            return bible['characters'][token].split(':', 1)[0].strip()
        subject = TOKEN.sub(lambda match: short_name(match.group(1)), still['prompt'])
        cast = ' '.join(f"{short_name(n)}: {bible['characters'][n].split(':', 1)[-1].strip()}" for n in names)
        prompt = (f"{bible['style'].strip()} Scene: {subject.strip()}. "
                  + (f"Characters (keep their look exactly): {cast} " if cast else '')
                  + f"9:16 vertical, no text in image. Avoid: {', '.join(bible['negative'])}.")
        prompt, _ = design_prompt(prompt)
        result.append(ImageRequest(still['id'], 'scene', prompt, hashlib.sha256(prompt.encode()).hexdigest(), still['id'] + '.png'))
    return result


def check_continuity(stills, bible) -> list[dict[str, str]]:
    """Flag setting-vs-prop continuity mismatches before spending image credits."""
    rules = bible.get('continuity_rules', [])
    if not rules:
        return []
    requests = make_requests(stills, bible)
    issues: list[dict[str, str]] = []
    for still, req in zip(stills, requests, strict=True):
        scene_lower = still['prompt'].casefold()
        prompt_lower = req.prompt.casefold()
        for rule in rules:
            setting_hit = next((kw for kw in rule.get('setting_keywords', []) if kw.casefold() in scene_lower), None)
            if not setting_hit:
                continue
            forbidden_hit = next((term for term in rule.get('forbidden_terms', []) if term.casefold() in prompt_lower), None)
            if forbidden_hit:
                issues.append({
                    'still_id': still['id'],
                    'rule_id': str(rule.get('id', 'continuity')),
                    'setting': setting_hit,
                    'forbidden': forbidden_hit,
                    'message': str(rule.get('message', f'Forbidden term {forbidden_hit!r} in {setting_hit!r} scene')),
                })
    return issues


def reference_images_for(still: dict, bible: dict, root: Path = ROOT) -> dict[str, Path]:
    """Return existing canonical character reference sheets for tokens used in a still prompt."""
    ref_dir_raw = bible.get('reference_images_dir')
    if not ref_dir_raw:
        return {}
    ref_dir = Path(ref_dir_raw)
    if not ref_dir.is_absolute():
        ref_dir = root / ref_dir
    found: dict[str, Path] = {}
    for token in dict.fromkeys(TOKEN.findall(still.get('prompt', ''))):
        for ext in ('.png', '.jpg', '.jpeg', '.webp'):
            candidate = ref_dir / f'{token}{ext}'
            if candidate.is_file():
                found[token] = candidate
                break
    return found


def catalog_hit(catalog, request):
    # A plan must not create a database, journal, or library directories.
    index = catalog.root / 'index.sqlite3'
    if not index.is_file():
        return None
    with sqlite3.connect(f'{index.resolve().as_uri()}?mode=ro', uri=True) as db:
        row = db.execute('SELECT path FROM images WHERE prompt_hash=? ORDER BY created_at DESC LIMIT 1',
                         (prompt_hash(request.prompt, 'codex'),)).fetchone()
    return (catalog.root / row[0]) if row and (catalog.root / row[0]).is_file() else None


def plan_requests(requests, folder, catalog):
    plan = []
    seen = set()
    for request in requests:
        if (folder / request.filename).is_file():
            state = 'exists'
        elif catalog_hit(catalog, request) or request.prompt in seen:
            state = 'reuse'
        else:
            state = 'draw'
        seen.add(request.prompt)
        plan.append((request, state))
    return plan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('episode')
    parser.add_argument('--yes', action='store_true')
    parser.add_argument('--max-images', type=int, default=0)
    parser.add_argument('--strict-continuity', action='store_true', help='refuse to run if continuity rules flag any still')
    args = parser.parse_args()
    if args.max_images < 0:
        parser.error('--max-images must be nonnegative')
    ep = load_episode(args.episode)
    bible = json.loads(BIBLE.read_text(encoding='utf-8'))
    issues = check_continuity(ep.data['stills'], bible)
    for issue in issues:
        print(f"CONTINUITY WARN [{issue['still_id']}] ({issue['rule_id']}): {issue['message']}", flush=True)
    if issues and args.strict_continuity:
        raise SystemExit(f'Refusing: {len(issues)} continuity issue(s) found.')
    requests = make_requests(ep.data['stills'], bible)
    catalog = ImageCatalog()
    folder = ep.directory / 'stills'
    plan = plan_requests(requests, folder, catalog)
    for request, state in plan:
        print(f'{request.id}: {state}')
    print(f"Existing: {sum(s == 'exists' for _, s in plan)}; catalogue reuse: {sum(s == 'reuse' for _, s in plan)}; draw: {sum(s == 'draw' for _, s in plan)}", flush=True)
    if not args.yes:
        return
    if sum(s == 'draw' for _, s in plan) > args.max_images:
        raise SystemExit('Refusing: planned image calls exceed --max-images.')
    provider = CatalogedProvider(CodexImageProvider(max_images=args.max_images), catalog, topic='mahabharata',
                                 used_by=f"mahabharata-ep{ep.data['episode']:02d}")
    for request, state in plan:
        if state == 'exists':
            catalog.add(folder / request.filename, {'source': 'ai', 'provider': 'codex', 'model': 'codex',
                        'prompt': request.prompt, 'topic': 'mahabharata', 'character': ', '.join(d['name'] for d in matching_designs(request.prompt, catalog)) or None, 'used_by': [provider.used_by]})
            continue
        if any((folder / (request.id + ext)).exists() for ext in ('.jpg', '.jpeg', '.webp')):
            raise FileExistsError(f'Alternate image already exists for {request.id}; preserve it before continuing')
        path = provider.get(request, folder)
        if path != folder / request.filename:
            # Catalogue entries may be JPEG or WebP; retain the copied original.
            from PIL import Image
            target = folder / request.filename
            with Image.open(path) as image, target.open('xb') as output:
                image.save(output, format='PNG')


if __name__ == '__main__':
    main()
