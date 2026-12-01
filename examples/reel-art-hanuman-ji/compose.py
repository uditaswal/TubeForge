#!/usr/bin/env python3
"""Compose pinned local SVG parts and a short recipe; no models or production hooks."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def compose(recipe_path, output):
    recipe = json.loads(recipe_path.read_text())
    if recipe.get('asset') != 'shri-hanuman-ji-mountain-v1' or recipe.get('lighting') not in ('moonlit', 'dawn'):
        raise ValueError('Choose the versioned mountain asset and an existing lighting treatment')
    if set(recipe) - {'asset', 'lighting'}:
        raise ValueError('Unknown recipe field; poses require separately reviewed artwork')
    source_manifest = json.loads((ROOT / 'assets.json').read_text())
    svg = ET.Element(f'{{{NS}}}svg', {'viewBox': '0 0 540 960', 'width': '1080', 'height': '1920'})
    ET.SubElement(svg, f'{{{NS}}}title').text = 'Shri Hanuman ji carrying the mountain'
    ET.SubElement(svg, f'{{{NS}}}desc').text = 'Original devotional vector study: a dignified expression, mukut, tilak, sacred thread and an open hand supporting the mountain. Draft for operator review.'
    hashes = {}
    for part in ('background', 'character', 'mountain'):
        data = (ROOT / 'assets' / f'{part}.svg').read_bytes()
        hashes[part] = digest(data)
        if hashes[part] != source_manifest[part]:
            raise ValueError(f'{part}: source changed; review and update the source manifest deliberately')
        if part == 'background' and recipe['lighting'] == 'dawn':
            text = data.decode().replace('#080f27', '#35203b').replace('#183a4a', '#815256').replace('#768b83', '#d4a278')
            data = text.encode()
        for child in ET.fromstring(data):
            svg.append(child)
    # Stable IDs make the bound scene auditable without repeating geometry in prompts.
    elements = []
    counters = {}
    def bind(parent, parent_id=None):
        for child in parent:
            tag = child.tag.rsplit('}', 1)[-1]
            if tag in ('title', 'desc', 'defs'):
                continue
            if not child.get('id'):
                key = parent_id or 'scene'
                counters[key] = counters.get(key, 0) + 1
                child.set('id', f'{key}.detail-{counters[key]:03}')
            ident = child.get('id')
            elements.append({'id': ident, 'tag': tag, 'parent': parent_id, 'role': ident.replace('.', ' ')})
            bind(child, ident)
    bind(svg)
    scene = {'version': 2, 'phase': 'bound', 'intent': 'Respectful reusable vertical-reel illustration of Shri Hanuman ji carrying the mountain',
             'canvas': {'viewBox': [0, 0, 540, 960], 'background': recipe['lighting']},
             'art_direction': {'description': 'Devotional painted-vector illustration, sculpted warm forms, restrained gold detail and cool atmospheric depth'},
             'elements': elements,
             'constraints': ['Reserve top 80 and bottom 160 logical pixels for optional reel UI/captions; no text baked in', 'Retain exact reviewed character identity and mountain support contact'],
             'assumptions': ['Single authored flying pose; future poses require separate drawing and review']}
    output.mkdir(parents=True, exist_ok=True)
    data = ET.tostring(svg, encoding='utf-8', xml_declaration=True)
    (output / 'artwork.svg').write_bytes(data)
    (output / 'scene.json').write_text(json.dumps(scene, ensure_ascii=False, indent=2) + '\n')
    manifest = {'asset': recipe['asset'], 'recipe': recipe, 'recipe_bytes': recipe_path.stat().st_size,
                'source_sha256': hashes, 'svg_sha256': digest(data), 'paid_generation_calls': 0,
                'video_generated': False, 'native_png_size': [1080, 1920], 'status': 'draft_for_operator_review'}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({'svg_sha256': digest(data), 'recipe_bytes': recipe_path.stat().st_size, 'output': str(output)}))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recipe', type=Path, default=ROOT / 'recipes/moonlit.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    compose(args.recipe, args.output)
