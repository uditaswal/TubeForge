# Style presets

A style preset bundles a look, audio mix, voice and language so any Studio input method can pick one name.
Source of truth: `config/style-presets.json`; code: `src/tubeforge/domain/style_presets.py`; API: `GET /api/style-presets`
(`src/tubeforge/api/style_presets.py`). The registry is read-only.

## Fields
`id` (`^[a-z0-9-]{1,60}$`), `label`, `description`, `pipeline` (`story|kahani|illustrated`, must be a key in
`pipeline/registry.py` `PIPELINES`), `visual_style` (goes into `TopicRequest.visual_style`), `audio_preset` (must exist in
`config/audio-presets.json` or be `standard`), `voice_id` (optional), `language` (`en|hi`), `prompt_profile` (optional),
`topic_pack` (optional), `recommended_count` (optional int), `music_policy` (`selected-track|synthesized|none`), `notes`.
A bad pipeline or audio preset raises `ValueError` naming the preset and the value.

## Shipped presets
- `standard` (default): pipeline `story`, `cinematic-tech`, audio `standard`, English.
- `tech-explainer`: the original rate-limiting look; same settings as `standard`, kept as a named choice.
- `mahabharat-epic`: pipeline `illustrated`, `illustrated-cuts`, audio `mahabharat-epic`, voice `hm_omega`, Hindi,
  profile `m6-content-illustrated-v1`, topic pack `mahabharat`, recommended count 5, selected-track music.

## Helpers
`get_preset(None)` returns `standard`; unknown ids raise `KeyError` listing known ids. `style_defaults(preset)` returns
`{visual_style, audio_preset, voice_id, language}` to merge into a request. `resolve(visual_style, audio_preset)` finds
the preset matching saved fields (or `None`).

## Add a preset
Add an object to `config/style-presets.json`, referencing an existing pipeline and audio preset, then run
`tests/test_style_presets.py`. Never change `standard`.

## Guarantee
`standard` equals today's default (Story look `cinematic-tech`, standard audio, no voice override). Choosing it, or no
preset, must keep existing behaviour byte-identical; the epic audio is never the default.
