"""Free dry run of a long-form script: estimated word timing (no Chirp, no Whisper) -> one still per beat + contact sheet.

Usage: PYTHONPATH=src .venv-benchmark/bin/python scripts/longform_tech/dry_run.py <spec folder> <out dir> [c00,c01] [--art <art dir>]
Use it after every script or kit edit, before paying for voice. Captures each scene at 85 % of its length.
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from tubeforge.pipeline import longform_tech as lf
from tubeforge.rendering.tech import frames
folder, out = Path(sys.argv[1]), Path(sys.argv[2])
spec = json.loads((folder/'spec.json').read_text())
beats = lf.parse_script(folder/spec['script'])
if len(sys.argv) > 3 and not sys.argv[3].startswith('--'): beats = [b for b in beats if b.chapter in sys.argv[3].split(',')]
pos, placed, last = lf.LEAD, [], beats[0].chapter
for b in beats:
    if b.chapter != last: pos += lf.CHAPTER_GAP - lf.BEAT_GAP; last = b.chapter
    for k,(text,pause) in enumerate(b.chunks):
        d = len(text.split())/2.55
        placed.append({'beat':b.index,'chunk':k,'text':text,'pause':pause,'start':pos,'end':pos+d}); pos += d + max(pause, lf.BEAT_GAP if k==len(b.chunks)-1 else pause)
import numpy as np
voice = np.zeros(int((pos+lf.TAIL)*48000), np.float32)
for c in placed:
    a,e = int(c['start']*48000), int(c['end']*48000); voice[a:e] = 0.2*np.sin(np.arange(e-a)/9.0)*(0.5+0.5*np.sin(np.arange(e-a)/4000))
words = []
for c in placed:
    from tubeforge.media.word_timing import estimate_words
    words += [{'w':w.word,'s':w.start,'e':w.end,'b':c['beat']} for w in estimate_words(c['text'], c['start'], c['end'])]
tl = lf.build_timeline(beats, voice, placed, words, spec)
out.mkdir(parents=True, exist_ok=True); (out/'timeline.json').write_text(json.dumps(tl))
root = Path('.').resolve(); lf.copy_assets(root, folder, out)
art = Path(sys.argv[sys.argv.index('--art') + 1]) if '--art' in sys.argv else None
if art and art.exists():
    (out / 'art').mkdir(exist_ok=True)
    for f in art.glob('*.png'):
        target = out / 'art' / f.name
        if not target.exists(): target.symlink_to(f.resolve())
page = frames.stage_page(root/'src/tubeforge/rendering/tech/longform_kit.html', out, 'kit.html', {'BRAND':spec.get('brand','ProtoTech'),'TOPIC':spec.get('topic','Tech')})
paths = frames.render_stills(page, tl, out/'stills', offset=None, width=1920, height=1080)
frames.contact_sheet(paths, out/'sheet.png', columns=6, width=320)
print(len(paths), 'stills', round(tl['total']/60,1), 'min est', 'sfx', len(tl['sfx']))
