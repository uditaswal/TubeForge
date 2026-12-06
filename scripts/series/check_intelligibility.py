"""Is the narration still understandable under the music? Transcribe the final mix and the clean narration with local Whisper and compare both to the script.

    PYTHONPATH=src python -m scripts.series.check_intelligibility data/series/mahabharata/ep01 [--model <faster-whisper snapshot dir>]

Prints word-level similarity (0..1) of the transcript to the script for the clean voice and for the final mix, and the drop between them. This is a
machine proxy for "can a listener follow the words"; it does NOT replace listening for pacing, tone or pronunciation. Writes qa/intelligibility.json.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from scripts.series.episode_spec import ROOT, load_episode


def words(text: str) -> list[str]:
    return [w for w in re.sub(r"[^\wऀ-ॿ ]+", " ", text).split() if w]


def similarity(reference: str, heard: str) -> float:
    return difflib.SequenceMatcher(None, words(reference), words(heard)).ratio()


def load_16k(wav: Path):
    import numpy as np
    import soundfile as sf
    from tubeforge.media import mastering
    data, rate = sf.read(str(wav), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    return np.asarray(mastering.resample_soxr(data, rate, 16000) if rate != 16000 else data, dtype="float32")


def transcribe(model, wav: Path) -> str:
    segments, _ = model.transcribe(load_16k(wav), language="hi", beam_size=1, vad_filter=False)
    return " ".join(s.text for s in segments)


def mix_source(episode_dir: Path, audio: Path | None) -> Path:
    return audio if audio is not None else episode_dir / "final.mp4"


def extract_audio(source: Path, destination: Path) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", str(destination)], check=True)


def write_result(out: Path, result: dict, overwrite: bool = False) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w" if overwrite else "x", encoding="utf-8") as f:
        json.dump(result, f, indent=1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("episode", type=Path)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--audio", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    ep = load_episode(a.episode)
    out = a.out if a.out is not None else ep.directory / "qa/intelligibility.json"
    if a.out is not None and out.exists():   # the default qa/intelligibility.json is rewritten as before; an explicit --out is never overwritten
        raise FileExistsError(f"refusing to overwrite {out}")
    model_dir = a.model or next(iter(sorted((ROOT / "data/benchmark/models/models--Systran--faster-whisper-small/snapshots").glob("*/model.bin"))), None)
    if model_dir is None:
        raise SystemExit("faster-whisper small model not found; pass --model")
    from faster_whisper import WhisperModel
    model_dir = model_dir if model_dir.is_dir() else model_dir.parent
    model = WhisperModel(str(model_dir), device="cpu", compute_type="int8", cpu_threads=2)
    script = " ".join(ep.data["lines"])
    voice = ep.directory / "work/voice.wav"
    source = mix_source(ep.directory, a.audio)
    with tempfile.TemporaryDirectory() as tmp:
        mix = Path(tmp) / "mix.wav"
        extract_audio(source, mix)
        clean, mixed = similarity(script, transcribe(model, voice)), similarity(script, transcribe(model, mix))
    result = {"clean_voice_similarity": round(clean, 3), "final_mix_similarity": round(mixed, 3), "drop": round(clean - mixed, 3),
              "mix_file": source.name, "model": model_dir.name,
              "note": "machine proxy only; listen for pacing, tone and pronunciation"}
    write_result(out, result, overwrite=a.out is None)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
