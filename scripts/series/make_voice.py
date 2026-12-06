"""Prepare cached Chirp lines and join them; uncached characters require a budget."""
from __future__ import annotations

import argparse
import json
import numpy as np
from tubeforge.media import speech, speech_text
from tubeforge.providers.voice import google_tts as g
from scripts.series.episode_spec import load_episode


def join_lines(clips, rate: int, gaps, tail: float):
    if len(gaps) != max(0, len(clips) - 1) or any(g < 0 for g in gaps) or tail < 0:
        raise ValueError('provide one nonnegative gap between each pair of lines and a nonnegative tail')
    parts, starts, position = [], [], 0
    for i, clip in enumerate(clips):
        starts.append(position / rate)
        clip = np.asarray(clip, dtype=np.float32)
        parts.append(clip)
        position += len(clip)
        if i < len(gaps):
            silence = np.zeros(round(gaps[i] * rate), dtype=np.float32)
            parts.append(silence)
            position += len(silence)
    end = position / rate
    parts.append(np.zeros(round(tail * rate), dtype=np.float32))
    result = np.concatenate(parts)
    return result, {'rate': rate, 'starts': starts, 'dur': len(result) / rate, 'voice_end': end}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('episode')
    parser.add_argument('--voice', default=g.CHIRP_VOICE)
    parser.add_argument('--max-chars', type=int, default=0)
    parser.add_argument('--gap', type=float, default=0.4)
    parser.add_argument('--tail', type=float, default=3.2)
    parser.add_argument('--hook-gap', type=float, default=0.8, help='pause after the first line')
    parser.add_argument('--pre-end-gap', type=float, default=0.5, help='pause before the last line')
    args = parser.parse_args()
    ep = load_episode(args.episode)
    client = g.GoogleTtsClient(g.default_root())
    lexicon = g.load_lexicon()
    for key, value in ep.data.get('pronunciations', {}).items():
        lexicon[key] = (value, 'ipa') if isinstance(value, str) else (value['pronunciation'], value.get('encoding', 'ipa'))
    texts = [speech_text.prepare(text, 'hi') for text in ep.data['lines']]
    pending = set()
    for text in texts:
        applied = g.applicable_pronunciations(text, lexicon)
        if len(applied) > 1:
            raise ValueError('Chirp supports at most one configured pronunciation per line')
        key = g.chirp_cache_key(text, args.voice, g.CHIRP_LANGUAGE, 1.0, applied)
        if not (client.cache_dir / f'{key}.wav').is_file():
            pending.add((key, text))
    chars = sum(len(text) for _, text in pending)
    print(f'Uncached characters potentially billed: {chars}', flush=True)
    if args.max_chars < 0 or chars > args.max_chars:
        raise SystemExit('Refusing: uncached characters exceed --max-chars.')
    clips, rate, billed = [], None, 0
    for text in texts:
        result = client.synthesize_chirp(text, voice=args.voice, lexicon=lexicon)
        pcm, this_rate = g.decode_wav(result.wav)
        if rate is not None and rate != this_rate:
            raise ValueError('Google returned inconsistent sample rates')
        rate = this_rate
        billed += result.characters
        clips.append(speech.trim(pcm, rate, threshold=0.008, lead=0.03, tail=0.08))
    gaps = [args.gap] * (len(clips) - 1)
    if len(gaps) >= 2:
        gaps[0] = args.hook_gap          # a held beat after the opening hook
        gaps[-1] = args.pre_end_gap      # a breath before the closing line
    audio, meta = join_lines(clips, rate, gaps, args.tail)
    work = ep.directory / 'work'
    work.mkdir(exist_ok=True)
    np.save(work / 'voice.npy', audio)
    import soundfile as sf
    sf.write(work / 'voice.wav', audio, rate)      # the narration alone, used by QA caption drift
    meta['billed_characters'] = billed
    (work / 'voice.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    print(f'Billed characters: {billed}')

if __name__ == '__main__':
    main()
