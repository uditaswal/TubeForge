# Illustrated Cuts caption timing

Illustrated Cuts aligns the clean narration stem to the exact synthesized sentences with the shared local multilingual Whisper stage. Each scene matches its Roman caption words, in order, to the Hindi script using approximate spelling matches. This allows omitted words and different spellings. Paraphrases and repeated words can still map ambiguously. A displayed line break (`|`) stays within the same cue.

A phrase appears at its first matched measured word and clears at the end of its last one. Pauses between phrases stay clear. If a phrase has no measured word, the renderer logs the scene and phrase range and splits the available interval by character count. A scene with no measurements keeps its previous lead, tail and split. A phrase spanning a measured sentence and an estimated sentence retains the available timing at both ends and logs the estimated edge. The timeline labels these cues `partial`.

## Check a schedule

From the repo root, with the renderer environment active, run

```sh
PYTHONPATH=src python scripts/caption_sync_check.py JOB/reference/mix/voice.wav JOB/timeline.json
```

Use a timeline generated after this change. For a single short narration, the second argument can instead be a JSON list such as

```json
[{"text":"Ek|raja","spoken":"एक राजा","start":0.1,"end":1.4}]
```

Times are absolute seconds. Supply the exact spoken text when it differs from the display text. Plain strings are also accepted when the caption is the transcript. For longer audio, use the timeline format with sentence text and absolute spans in `voice_lines`. The shared aligner accepts clips up to 30 seconds including its 50 ms context on each side.

The checker prints the scheduled and measured intervals, signed differences (scheduled minus measured), and the greatest absolute edge error in milliseconds over measured phrases. A row marked `derived` uses the proposed schedule and cannot measure an existing video's drift. Phrases missing either measured edge print `NA` and give exit status 1. Rendered frames can differ from the schedule by one frame interval.

The checker and Shantanu proof accept `--model PATH` for an installed multilingual faster-whisper directory. The default looks in the TubeForge model cache for the configured small or medium snapshot. Run the v4 video script with `PYTHONPATH=src` and pass `--script ORIGINAL.json` if the original narration sidecars are outside its work directory's `voice_lines/` folder.
