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


def _directions_by_line(ep) -> dict[int, dict]:
    return {int(row['line']): row for row in ep.data.get('voice_directions', [])}


def _synthesize_synthetic(text: str, rate: int = 24000, speaking_rate: float = 1.0) -> np.ndarray:
    """Offline zero-cost speech-envelope tone for pipeline smoke tests (never for production)."""
    words = max(2, len(text.split()))
    dur = max(0.8, (words / 2.4) / max(0.5, speaking_rate))
    t = np.linspace(0.0, dur, int(dur * rate), endpoint=False, dtype=np.float32)
    env = np.clip(np.sin(np.pi * t / dur) * 2.5, 0.0, 1.0) * (0.65 + 0.35 * np.sin(2 * np.pi * 3.5 * t))
    return (0.18 * env * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('episode')
    parser.add_argument('--provider', choices=('chirp', 'gemini', 'kokoro', 'synthetic'), default='chirp',
                        help='voice backend: chirp (Chirp 3 HD), gemini (Gemini TTS w/ style prompts), kokoro (local), synthetic (offline test)')
    parser.add_argument('--voice', default=g.CHIRP_VOICE)
    parser.add_argument('--gemini-voice', default='Schedar', help='Gemini TTS voice name when --provider=gemini')
    parser.add_argument('--gemini-style', default='Read aloud in a dignified, warm storyteller tone.',
                        help='default style prompt for --provider=gemini (overridden per line by voice_directions)')
    parser.add_argument('--max-chars', type=int, default=0)
    parser.add_argument('--gap', type=float, default=0.4)
    parser.add_argument('--tail', type=float, default=3.2)
    parser.add_argument('--hook-gap', type=float, default=0.8, help='pause after the first line')
    parser.add_argument('--pre-end-gap', type=float, default=0.5, help='pause before the last line')
    args = parser.parse_args()
    ep = load_episode(args.episode)
    directions = _directions_by_line(ep)
    texts = [speech_text.prepare(text, 'hi') for text in ep.data['lines']]
    clips, rate, billed = [], None, 0
    if args.provider == 'synthetic':
        rate = 24000
        for idx, text in enumerate(texts):
            line_rate = float(directions.get(idx, {}).get('rate', 1.0))
            clips.append(_synthesize_synthetic(text, rate=rate, speaking_rate=line_rate))
    elif args.provider == 'kokoro':
        from tubeforge.media import voice as local_voice
        engine = local_voice.load_kokoro()
        for idx, text in enumerate(texts):
            line_rate = float(directions.get(idx, {}).get('rate', 1.0))
            pcm, this_rate = engine.create(text, voice=args.voice if args.voice.startswith('h') else 'hm_omega', speed=line_rate, lang='hi')
            rate = this_rate
            clips.append(speech.trim(np.asarray(pcm, dtype=np.float32), rate, threshold=0.008, lead=0.03, tail=0.08))
    elif args.provider == 'gemini':
        client = g.GoogleTtsClient(g.default_root())
        pending: dict[str, int] = {}
        configs = []
        for idx, text in enumerate(texts):
            d = directions.get(idx, {})
            cfg = g.VoiceConfig(
                language_code=g.CHIRP_LANGUAGE,
                voice_name=args.gemini_voice,
                prompt=str(d.get('style', args.gemini_style)),
                speaking_rate=float(d.get('rate', 1.0)),
            ).validated()
            configs.append(cfg)
            key = g.cache_key(text, cfg)
            if not (client.cache_dir / f'{key}.wav').is_file():
                # Match GoogleTtsClient.synthesize() accounting: both text and style prompt are counted.
                pending[key] = len(text.strip()) + len(cfg.prompt)
        chars = sum(pending.values())
        print(f'Uncached characters potentially billed (gemini, text+prompt): {chars}', flush=True)
        if args.max_chars < 0 or chars > args.max_chars:
            raise SystemExit('Refusing: uncached characters exceed --max-chars.')
        for text, cfg in zip(texts, configs, strict=True):
            result = client.synthesize(text, cfg)
            pcm, this_rate = g.decode_wav(result.wav)
            if rate is not None and rate != this_rate:
                raise ValueError('Google returned inconsistent sample rates')
            rate = this_rate
            billed += result.characters
            clips.append(speech.trim(pcm, rate, threshold=0.008, lead=0.03, tail=0.08))
    else:
        client = g.GoogleTtsClient(g.default_root())
        lexicon = g.load_lexicon()
        for key, value in ep.data.get('pronunciations', {}).items():
            lexicon[key] = (value, 'ipa') if isinstance(value, str) else (value['pronunciation'], value.get('encoding', 'ipa'))
        pending = set()
        rates = []
        for idx, text in enumerate(texts):
            line_rate = float(directions.get(idx, {}).get('rate', 1.0))
            rates.append(line_rate)
            applied = g.applicable_pronunciations(text, lexicon)
            if len(applied) > 1:
                raise ValueError('Chirp supports at most one configured pronunciation per line')
            key = g.chirp_cache_key(text, args.voice, g.CHIRP_LANGUAGE, line_rate, applied)
            if not (client.cache_dir / f'{key}.wav').is_file():
                pending.add((key, text))
        chars = sum(len(text) for _, text in pending)
        print(f'Uncached characters potentially billed: {chars}', flush=True)
        if args.max_chars < 0 or chars > args.max_chars:
            raise SystemExit('Refusing: uncached characters exceed --max-chars.')
        for text, line_rate in zip(texts, rates, strict=True):
            result = client.synthesize_chirp(text, voice=args.voice, speaking_rate=line_rate, lexicon=lexicon)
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
    for idx in range(len(gaps)):
        if idx in directions and 'pause_after_s' in directions[idx]:
            gaps[idx] = float(directions[idx]['pause_after_s'])
    audio, meta = join_lines(clips, rate, gaps, args.tail)
    work = ep.directory / 'work'
    work.mkdir(exist_ok=True)
    np.save(work / 'voice.npy', audio)
    import soundfile as sf
    sf.write(work / 'voice.wav', audio, rate)      # the narration alone, used by QA caption drift
    meta['billed_characters'] = billed
    meta['provider'] = args.provider
    if directions:
        meta['voice_directions'] = [directions[i] for i in sorted(directions)]
    (work / 'voice.json').write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'Billed characters: {billed}')

if __name__ == '__main__':
    main()
