"""Build self-contained listening comparison pages from a music manifest."""
import argparse
import html
import json
from pathlib import Path


def e(value):
    return html.escape(str(value), quote=True)


def audio(path, label, loop=False):
    return f'<div><p>{e(label)}</p><audio controls preload="none" src="{e(path)}"{" loop" if loop else ""}></audio></div>'


def copy_block(value):
    return f'<pre>{e(value)}</pre><button type="button" class="copy">Copy</button>'


def page(title, body, other, hint):
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>''' + e(title) + '''</title><style>
*{box-sizing:border-box}body{background:#0b1020;color:#e8ecf8;font:16px/1.5 system-ui,sans-serif;max-width:72rem;margin:auto;padding:1rem}article,section{background:#172238;border:1px solid #36435c;border-radius:12px;padding:1rem;margin:1rem 0;min-width:0}a{color:#a9d6ff;overflow-wrap:anywhere}button{min-height:44px;min-width:44px}input{width:22px;height:22px;vertical-align:middle}label{display:inline-block;min-height:44px}audio{width:100%;min-width:0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;background:#0b1020;padding:.75rem}table{width:100%;border-collapse:collapse;table-layout:fixed}td,th{text-align:left;padding:.4rem;border-bottom:1px solid #526078;overflow-wrap:anywhere}.pair{display:grid;gap:1rem}.badge{display:inline-block;background:#835800;color:white;padding:.3rem .6rem;border-radius:.3rem;font-weight:bold}.muted{color:#bac8de}@media(min-width:700px){.pair{grid-template-columns:1fr 1fr}}
</style></head><body><nav><a href="''' + e(other[0]) + '">' + e(other[1]) + '</a></nav>' + (f'<p>{e(hint)}</p>' if hint else '') + body + '''<script>
document.querySelectorAll('audio').forEach(a=>a.addEventListener('play',()=>{const pair=a.closest('.pair');const other=pair&&[...pair.querySelectorAll('audio')].find(x=>x!==a);if(other&&document.querySelector('#keep')?.checked&&Number.isFinite(other.currentTime))a.currentTime=other.currentTime;document.querySelectorAll('audio').forEach(x=>{if(x!==a)x.pause()})}));document.querySelectorAll('.copy').forEach(b=>b.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(b.previousElementSibling.textContent);b.textContent='Copied'}catch(e){b.textContent='Copy failed'}}));
</script></body></html>'''


def tracks_page(m, hint):
    cards = []
    for t in m['tracks']:
        source = str(t['source_url'])
        link = f'<a href="{e(source)}">{e(source)}</a>' if source.startswith(('http://', 'https://')) else e(source)
        badge = '<span class="badge">NOT VERIFIED</span>' if any('NOT VERIFIED' in str(t[k]) for k in ('content_id_note', 'verified_by', 'licence', 'source_url')) else ''
        cards.append(f'''<article><h2>{e(t['title'])}</h2>{badge}<p>{e(t['artist'])} — {e(t['role'])}</p>{audio(t['clip'], 'Track clip', t['loop'])}<p>{e(t['clip_note'])}; normalised to {float(t['clip_lufs']):.1f} LUFS</p><p>Licence: <a href="{e(t['licence_url'])}">{e(t['licence'])}</a> · <span class="badge">credit {'required' if t['credit_required'] else 'optional'}</span></p>{copy_block(t['credit_text'])}<p>Source: {link}</p><p>Content ID: {e(t['content_id_note'])}</p><p>Verified by {e(t['verified_by'])} on {e(t['verified_on'])}</p><p>Episodes used: {e(', '.join(map(str, t['used_in_episodes'])))}</p></article>''')
    return page('The six chosen tracks', '<h1>The six chosen tracks</h1><p>Clips are loudness-matched so you compare the music, not the volume.</p>' + ''.join(cards), ('story-audio-compare.html', 'Story audio comparison'), hint)


def stamp(s):
    s = int(s)
    return f'{s//60:02d}:{s%60:02d}'


def story_page(m, hint):
    nav = ' '.join(f'<a href="#ep{i}">Episode {i}</a>' for i, _ in enumerate(m['episodes'], 1))
    sections = []
    for i, ep in enumerate(m['episodes'], 1):
        rows = ''.join(f"<tr><td>{stamp(s['start_s'])}–{stamp(s['end_s'])}</td><td>{e(s['track'])}</td><td>{e(s['role'])}</td></tr>" for s in ep['segments'])
        hits = ''.join(f"<p>Hit {stamp(h['time_s'])}: {e(h['why'])}</p>" for h in ep['hits'])
        sting = ep['sting']
        sting_line = f"<p>Sting {stamp(sting['time_s'])}: {e(sting['why'])}</p>" if sting else '<p>Sting: none</p>'
        cm, nm = ep['current_measure'], ep['new_measure']
        intel = ep.get('intelligibility')
        ir = (f"<tr><td>Clean voice similarity</td><td colspan=2>{e(intel['clean_voice_similarity'])}</td></tr><tr><td>New mix similarity</td><td colspan=2>{e(intel['final_mix_similarity'])}</td></tr><tr><td>Drop</td><td colspan=2>{e(intel['drop'])}</td></tr>" if intel else '')
        sections.append(f'''<section id="ep{i}"><h2>Episode {i}: {e(ep['title'])}</h2><div class="pair">{audio(ep['current'], 'CURRENT')}{audio(ep['new'], 'NEW')}</div><p>{e(ep['summary'])}</p><details><summary>Music plan</summary><table><thead><tr><th>Start–end</th><th>Track</th><th>Role</th></tr></thead><tbody>{rows}</tbody></table>{hits}{sting_line}</details><table><caption>machine proxy from local Whisper small; it does not replace listening</caption><thead><tr><th>Measurement</th><th>CURRENT</th><th>NEW</th></tr></thead><tbody><tr><td>LUFS</td><td>{e(cm['lufs'])}</td><td>{e(nm['lufs'])}</td></tr><tr><td>True peak dBTP</td><td>{e(cm['true_peak_dbtp'])}</td><td>{e(nm['true_peak_dbtp'])}</td></tr>{ir}</tbody></table><p>{e(cm['note'])}</p><h3>Credits</h3>{copy_block(ep['credits'])}</section>''')
    full = m['full_story']
    players = ''.join(audio(full[k]['file'], f"{label} — {full[k]['duration_s']} s, {full[k]['lufs']} LUFS, {full[k]['true_peak_dbtp']} dBTP") for k, label in [('current', 'CURRENT joined'), ('new', 'NEW')])
    body = f'''<h1>Story audio comparison</h1><p>Nobody has listened to the NEW mixes yet. The numbers are machine measurements, not a verdict.</p><nav>{nav}</nav><label><input id="keep" type="checkbox" checked> Keep position when switching</label>{''.join(sections)}<section><h2>Full story</h2><p>Gap: {e(m['gap_s'])} s</p><div class="pair">{players}</div></section>'''
    return page('Story audio comparison', body, ('music-six.html', 'The six chosen tracks'), hint)


def build(manifest, out_dir, tunnel_hint=''):
    m = json.loads(Path(manifest).read_text(encoding='utf-8'))
    out = Path(out_dir)
    paths = [out / 'music-six.html', out / 'story-audio-compare.html']
    if any(p.exists() for p in paths):
        raise FileExistsError('A comparison page already exists')
    pages = [tracks_page(m, tunnel_hint), story_page(m, tunnel_hint)]
    out.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        for path, content in zip(paths, pages):
            with path.open('x', encoding='utf-8') as f:
                created.append(path)
                f.write(content)
    except Exception:
        for path in created:
            path.unlink()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest_json', type=Path)
    parser.add_argument('--out-dir', required=True, type=Path)
    parser.add_argument('--tunnel-hint', default='')
    args = parser.parse_args()
    build(args.manifest_json, args.out_dir, args.tunnel_hint)


if __name__ == '__main__':
    main()
