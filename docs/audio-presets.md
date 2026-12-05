# Audio presets

Named mixes around a narration, defined in `config/audio-presets.json` and loaded by `tubeforge.media.audio_presets`
(`load_presets`, `get`). `tubeforge.media.preset_mix.apply_preset` renders one preset into a mono float32 mix before mastering.

**Standard guarantee.** `standard` is built in (the file cannot override it). `apply_preset` with `standard` returns
`voice + placed_bed` exactly (numpy-equal), and callers that get `standard` or `None` must take their existing code path.

Music levels are relative to the spine's `place_bed`, which sits the bed about 18.4 dB under the voice; the factors are computed
from `music_under_voice_db`, not hard-coded. Level is measured while the narrator speaks.

| Field | Meaning |
|---|---|
| `id`, `label`, `description` | identity and operator-facing text |
| `voice_id`, `voice_speed` | optional voice override (null keeps the pipeline's voice) |
| `line_gap_s`, `hook_gap_s`, `reveal_gap_s` | extra pause after a line, after the hook, before a reveal (used by the voice stage) |
| `music_under_voice_db` | `[intimate, climax]` dB under the voice |
| `swell_into_pauses` | music rises (about 5.6 dB) into speech pauses |
| `climax_start_scene` | scene index where the climax level starts (1.5 s ramp); null keeps one level |
| `sfx_per_cut` | whoosh+thud on scene starts, rotating swish/tick/thud on other cuts |
| `sfx_pack` | folder under `src/tubeforge/assets/sfx/` (`epic`) |
| `cue_layer` | riser and impact (bell+boom on the last of several) at dramatic scenes, with bed ducks via `dramatic_cue`; brand sting when the file exists |
| `silence_beats` | bed drops to silence 0.3 s before each dramatic scene |
| `ambience` | looped SFX name (e.g. `river`) under the intimate half |
| `brand_sting_path` | optional sting file; skipped when missing |

Shipped: `standard`, `mahabharat-epic` (14/7 dB, everything on), `documentary-calm` (12/10 dB, swell only).
