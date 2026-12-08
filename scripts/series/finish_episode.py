"""Finish one episode after its video is rendered: new-music mix + mux, promote to final.mp4, QA. Replaces four manual commands.

    PYTHONPATH=src python -m scripts.series.finish_episode data/series/mahabharata/ep09 [--skip-qa]

Needs ``EP/work/video.mp4`` (from ``make_video``). Runs ``make_audio_music2 --mux``, copies ``epNN_music2/final_new.mp4`` to ``EP/final.mp4`` and
``final_new.wav`` to ``EP/work/final.wav`` (an existing file is renamed ``.old-<timestamp>``, never deleted), writes the publishing package (``package_episode``), then runs ``qa_episode`` (an existing
qa/report.json and contact.png are set aside first, because qa_episode refuses to overwrite). Prints the QA gate statuses. Never publishes.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

PY = sys.executable


def set_aside(path: Path, stamp: str) -> None:
    if path.exists():
        path.rename(path.with_name(f'{path.name}.old-{stamp}'))


def finish(ep: Path, skip_qa: bool = False) -> dict:
    video = ep / 'work/video.mp4'
    if not video.is_file():
        raise SystemExit(f'{video} is missing: run make_video first')
    stamp = time.strftime('%Y%m%d-%H%M%S')
    subprocess.run([PY, '-m', 'scripts.series.make_audio_music2', str(ep), '--mux', str(video)], check=True)
    out = ep.parent / f'{ep.name}_music2'
    for src, dst in ((out / 'final_new.mp4', ep / 'final.mp4'), (out / 'final_new.wav', ep / 'work/final.wav')):
        if not src.is_file():
            raise SystemExit(f'{src} was not produced')
        set_aside(dst, stamp)
        shutil.copy2(src, dst)
    # Publishing package (Hinglish description, credits, SRT, research, storyboard, audio, style notes) for the
    # Generations "Description & files" panel; attach it after import with scripts/attach_generation_files.py.
    subprocess.run([PY, '-m', 'scripts.series.package_episode', str(ep)], check=True)
    if skip_qa:
        return {}
    for name in ('report.json', 'contact.png'):
        set_aside(ep / 'qa' / name, stamp)
    subprocess.run([PY, '-m', 'scripts.series.qa_episode', str(ep)], check=True, stdout=subprocess.DEVNULL)
    return json.loads((ep / 'qa/report.json').read_text())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('episode', type=Path)
    ap.add_argument('--skip-qa', action='store_true')
    a = ap.parse_args(argv)
    report = finish(a.episode, a.skip_qa)
    if report:
        print(report['status'], {k: v['status'] for k, v in report['gates'].items()})
        print('Now view', a.episode / 'qa/contact.png', '(tests and gates never replace looking at the frames)')
        return 0 if report['status'] == 'PASS' else 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
