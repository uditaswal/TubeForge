# Illustrated writer profile

`m6-content-illustrated-v1` is an opt-in writer profile for vertical Hindi
Illustrated Shorts. It produces one JSON `IllustratedPlan` with
`title`, `voice`, `scenes`, `sources`, `series_name` and `part`. Each
scene carries Devanagari narration, Roman Hinglish caption phrases, a
still-image prompt, a dramatic flag and the IDs of its supporting sources.
The module is **IMPLEMENTED** with local unit coverage.

## Runner integration

Import these functions from `tubeforge.providers.content.illustrated`.

| Interface | Behavior |
| --- | --- |
| `prepare_illustrated(request, *, max_chars, verified_sources_required=True)` | Takes a `ContentRequest` with the Illustrated profile, `9:16` aspect ratio and a Hindi language code. Returns `PreparedIllustrated(prompt, schema, resource_hashes, prompt_sha256, schema_sha256)`. Use the configured prompt cap for `max_chars`. |
| `bind_illustrated_output(raw, request, *, verified_sources_required=True)` | Takes JSON text or a decoded dict. Validates against the original request's sources and binds the request's `voice_id`, with `hf_beta` as the default. Returns the typed plan, or raises on failure. Use it for cached packages too. |
| `build_prompt(brief, sources, *, voice="hf_beta", verified_sources_required=True)` | Returns `(prompt, resource_hashes)` given a brief string or dict and a sequence of trusted `SourceReference` records. |
| `output_schema()` | Returns the closed schema for structured output on either host. |
| `parse_plan(raw, *, sources, verified_sources_required=True)` | Returns a fully validated plan or raises. |
| `validate_output(raw, *, sources, verified_sources_required=True)` | Returns `(plan, [])` or `(None, problems)` for writer repairs. Invalid input source packets fail before repair. |

The integrator can mirror Kahani's path-free generation and preflight
operations. Both Claude and Codex can reconstruct the prompt and its hashes
from the same typed request, source policy and configured cap. Send
`prepared.prompt` and `prepared.schema` to the existing provider adapter.
Bind the response before storing the plan. Use
`plan.model_dump(mode="json")` for the existing host success envelope's
`package` and pass the bound plan into the Illustrated pipeline. Keep the
normal attempt allowance, review and approval gates. This profile handles
generated narration. Exact-script requests fail preflight.

The writer's temporary schema definitions follow the renderer contract's
4–12-scene shape. When the renderer lands, replace the local schema alias with
`from tubeforge.rendering.illustrated.schema import IllustratedPlan, IllustratedScene`
and remove the now-unused temporary classes. Keep the writer-specific checks
in this module. They require 7–10 scenes, 80–150 narration words, at least two
dramatic scenes, and the exact image style suffix. Caption phrases consist of
two nonempty Roman lines separated by `|`, up to 24 characters per line.

The prompt embeds the canonical `yt-script` resources using the existing
wheel-aware resource loader and adds the Hinglish editorial guidance in
profile text. Hook craft, rhythm, visual content and source entailment need
editorial review. The validator checks structural and source-ID consistency.

### Source binding

`scene.source_ids` contains request IDs. `plan.sources` contains the exact
trusted titles of the records cited by scenes, once per distinct title.
Verified-source mode requires supporting excerpts and at least one citation
per scene. With research disabled, the operator's material is the evidence
and citation lists may be empty. Both modes reject unknown IDs and fabricated
source titles. Keep the original request source records with the plan for
review.

## Mahabharat topic pack

`mahabharat_topic_pack(n, episode_titles=None) -> list[TopicBrief]` returns
distinct, deterministic episode briefs. The default pool contains 20
Mahabharata episodes. A title list can prioritize any of those or explicitly
select one of the four Ramayana seeds. Titles are matched case-insensitively,
duplicates are ignored and remaining places are filled from the Mahabharata
pool in catalog order. Unknown titles and counts beyond the available pool
raise `ValueError`.

Each item has `title`, a two-line `seed`, `source_id`, `source_note`,
`source_url` and a formatted `brief` property. Use the title as the request's
topic and include `brief` in the request notes. The source note identifies
the episode and edition. For verified-source mode, use the note to select an
approved passage and attach that passage under the supplied ID as a
`SourceReference`. The seed provides a summary and sets the scope of the
narration. [Mahabharata, Ganguli translation](https://www.ibiblio.org/sripedia/ebooks/mb/index.html)
and [Valmiki Ramayana, IIT Kanpur](https://heritage.iitk.ac.in/VRAM).

## Accepted proof fixture

`tests/fixtures/illustrated_example.json` converts the operator's v3 Shantanu
and Ganga proof. It preserves all eight spoken beats from the local
`/home/uditaswal/tmp/v2/script.json` and uses the proof's `hm_omega` voice.
It keeps the captions from `scripts/viral_proof/v3_03_video.py` where they
fit and reflows or shortens overlong and single-line phrases. The scene
prompts and dramatic flags were added for this conversion. The paired test
source packet uses a synopsis to exercise citation binding. The fixture
preserves the proof's voice and wording, including its sequel tease.

Run the focused unit suite from the worktree root.

```bash
TMPDIR="$HOME/tmp" PYTHONPATH=src nice -n 10 \
  /home/uditaswal/docker/tubeforge/Youtube_Video_Producer/.venv-benchmark/bin/python \
  -m pytest -q tests/test_illustrated_writer.py
```
