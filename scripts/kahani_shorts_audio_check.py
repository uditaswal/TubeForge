#!/usr/bin/env python3
"""Render and measure the cached Rani dry stem through the Shorts master.

Run only when host memory is healthy, with scripts/with_disk_tmp.sh. This uses
local FFmpeg and multilingual Whisper; it makes no model-provider call.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import soundfile as sf

from tubeforge.rendering.kahani import clarity, mastering
from tubeforge.rendering.shorts import audio


def acceptance(baseline: dict, result: dict) -> dict[str, bool]:
    """Compare measured results, failing closed when required measurements are missing."""
    try:
        cer = float(result['intelligibility']['cer'])
        reference_cer = float(baseline['intelligibility']['cer'])
        return {
            'cer': cer <= .10 or cer <= reference_cer * .70,
            'presence_mud': result['mix_presence_to_mud_db'] >= baseline['mix_presence_to_mud_db'] + 4,
            'speech_background': result['speech_to_background_db'] >= 15,
            'reverb_tail': result['reverb_tail_db']['voice_stem'] <= baseline['reverb_tail_db']['voice_stem'] - 10,
            'loudness': -15 <= result['loudness']['lufs'] <= -13 and result['loudness']['true_peak_db'] <= -1.5,
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError('clarity report is missing a required measurement') from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry', type=Path, default=Path('artifacts/review/kahani-audio-ab/dry-reference-44100.wav'))
    parser.add_argument('--script', type=Path, default=Path('reels/rani-lakshmibai/tools/script.json'))
    parser.add_argument('--baseline', type=Path, default=Path('docs/evidence/kahani/audio-baseline.json'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model', choices=('small', 'medium'), default='small')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    samples, rate = sf.read(args.dry, dtype='float32')
    if samples.ndim != 1:
        raise ValueError('dry narration must be mono')
    voice = mastering.resample_soxr(samples, rate, audio.SR)
    narration = args.output / 'dry-48000.wav'
    sf.write(narration, voice, audio.SR, subtype='FLOAT')
    mix = audio.master(narration, (0.0,), args.output / 'shorts-master', templates=('hook',),
                       title='Rani Lakshmibai', sfx_enabled=False, clear_narration=True)
    report = clarity.build_report(mix, voice_path=mix.parent / 'voice.wav', script_path=args.script, model=args.model)
    baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
    checks = acceptance(baseline, report)
    (args.output / 'clarity-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (args.output / 'acceptance.json').write_text(json.dumps(checks, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(checks, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
