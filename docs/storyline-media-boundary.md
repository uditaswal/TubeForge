# Approved Kahani media selection integration

Status: **IMPLEMENTED**; the real local selected-music run reached final_ready and passed encoded technical QA; full audiovisual creative review remains pending. On 30 November the operator explicitly approved the narrow adapter/preview changes below and one local acceptance render, with no paid calls or uploads. The earlier boundary is reopened only for this integration.

The operator's 30 November instruction says: **“Add no audio, word-timing, mixing, mastering or render code. Use tubeforge.media and the registry.”** The binding series contract repeats this in `docs/render-spine.md`, “Series layer integration,” item 6. The series layer currently complies.

## Evidence before the approved change

- `scheduling/batch_requests.py`, `build_kahani_request`: explicitly overwrites `music_track` with `None`. An operator's selected catalogue track and “no music” choice therefore do not reach Kahani.
- `pipeline/kahani_local.py`, `KahaniLocalProducer.__call__`: accepts plan, sources, output folder and cancellation; it has no selected-music input.
- `pipeline/kahani_short.py`, `produce`: calls `synth_music` unconditionally, then the existing shared `media.mix.narration_mix` and `media.mastering.master_two_pass`.
- `api/app.py`, `list_voices` / `preview_voice`: lists configured generic narrator voices, uses an English sample and passes `language="en"`. The checked-in configurations list English voices only. A successful generic voice sample does not verify Kahani's `hf_alpha` / `hf_beta` samples.
- `media.voice` already has `language_for` and `kokoro_tts`; `media.mix.narration_mix` already supports a bed or `None`. No competing synthesis/mix implementation is needed.

## Approved narrow change

1. Retain the explicit music choice in the Kahani request, preserving the default synthesized behavior when no choice is made.
2. Resolve and freeze the existing catalogue identity/checksum at the ordinary request/adapter boundary. Pass it through the existing Kahani producer call. Refuse a missing/changed explicitly selected file rather than silently substituting music.
3. Let the existing producer select a catalogue bed, the synthesized default, or no bed; reuse existing decoding/resampling utilities and `tubeforge.media` for all audio processing. Preserve existing provenance, source binding, ownership/cancellation and render receipt checks. No new mixing, timing, mastering or renderer algorithm.
4. Adapt the existing configured-voice listing/preview endpoint for supported Hindi voices and Hindi sample text, reusing existing voice providers/cache. Never call a paid voice provider for a preview.

Files expected to change: `scheduling/batch_requests.py`, `pipeline/orchestrator.py` (arguments only), `pipeline/kahani_local.py`, `pipeline/kahani_short.py` (selection/provenance around existing shared calls), and `api/app.py` (existing previews). Update capability notes/tests as needed. Shared media algorithms and account/publishing permission rules remain unchanged.

## Acceptance and resource limit

- Focused tests: selected track/no-track/default propagation; altered checksum refusal; Hindi preview language/cache identity; existing ownership/cancellation checks.
- One local Hindi Short using an already accepted script/plan, an explicit local catalogue track and the existing shared production spine. No new writer/model API call, live upload or publication.
- Inspect frames, listen to the real voice/music result, and run the existing video QA including loudness/true-peak gates. One heavy job at a time after checking memory pressure; no software-GL/3D path.

The operator reopened this narrow integration boundary on 30 Nov. The completed local producer/preview evidence is in `storyline-autopilot-acceptance.md`; publication and full-motion creative approval remain separate.

## Approved implementation checkpoint

The selected music now reaches Kahani through a checksum-frozen catalogue record and the existing decoder/shared mix/master functions; silence and synthesized defaults are retained. Canonical Hindi preview voices use the existing local Kokoro adapter and language-aware cache. Focused tests and the signed-in fixture browser workflow pass; real selected-music production reached final_ready and passed technical QA; listening/full playback review remains pending. The isolated container needed task-local XDG directories and the supported `HYPERFRAMES_BROWSER_PATH` override; a real short capture passed before the full retry. See `storyline-autopilot-acceptance.md` for commands and current status.

Final changed-media regression: **35 passed**, 28.53 s, outside sandbox. The operator accepted the full presented audio mix as clear; full-motion creative review is unclaimed. Local feature integration is VERIFIED, ready for branch review.
