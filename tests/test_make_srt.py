import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "tech_short"))
import make_srt  # noqa: E402


def test_short_last_chunk_is_merged_without_losing_words():
    text = "We follow one failed payment from the tap to the bank in the full video. Watch it to learn observability from zero."
    out = make_srt.cues([text], [{"voice_start": 0.0, "voice_end": 10.0}])
    assert " ".join(t for _, _, t in out).split() == text.split()
    assert len({t for _, _, t in out}) == len(out)
    assert all(a < b for a, b, _ in out) and out[-1][1] == 10.0
