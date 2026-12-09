"""Instrument the retained v3 proof script to export its backing before mastering."""
from pathlib import Path

import numpy as np
import soundfile as sf

WORKTREE = Path(__file__).resolve().parents[2]
REVIEW = WORKTREE / "voice-lab/review"
ORIGINAL = WORKTREE.parents[2] / "tmp/v2"
SCRIPT = WORKTREE / "scripts/viral_proof/v3_02_audio.py"
raw = SCRIPT.read_text()
before_write, marker, _ = raw.partition('raw = W/"mix_raw.wav";')
if not marker or str(ORIGINAL) not in before_write:
    raise RuntimeError("Original v3 proof layout changed")
namespace = {"__file__": str(SCRIPT)}
# The retained script constructs its mix up to the first file-writing operation.
exec(compile(before_write, str(SCRIPT), "exec"), namespace)

original_pcm, _ = sf.read(ORIGINAL / "mix_raw.wav", dtype="int16")
reconstructed = namespace["m"]
reconstructed_pcm = (np.clip(reconstructed, -1, 1) * 32767).astype("<i2")
if not np.array_equal(original_pcm, reconstructed_pcm):
    raise RuntimeError("The reconstructed V3 premaster differs from the retained V3 premaster")

backing = reconstructed - namespace["voice_stem"]
np.save(REVIEW / "original-backing.npy", backing)
print(f"Recovered backing from exact reconstruction of {len(original_pcm)} original premaster samples")
