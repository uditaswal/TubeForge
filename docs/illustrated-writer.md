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

## Runtime path (T-W, **IMPLEMENTED**; fake-transport tests only, no live call made)

The orchestrator calls the same shape as Kahani:

```python
content.generate_illustrated(request, verified_sources_required=True, next_part_queued=False) -> IllustratedPlan
```

`request` is a `ContentRequest` with `prompt_version="m6-content-illustrated-v1"`, `aspect_ratio="9:16"`, a Hindi
language code and no exact script. `next_part_queued` is accepted and stored in the routing options so the signature
matches Kahani; the Illustrated prompt does not use it. The call goes through `ScriptOwnerRouter.generate_illustrated`
(factory.py) and then the owner's `HostRunnerContentProvider.generate_illustrated` /
`ClaudeHostRunnerContentProvider.generate_illustrated`.

| Piece | File | Mirrors |
| --- | --- | --- |
| Worker client: owner fence, preflight identity check, durable reservation, attempt allowance, rejected-draft record | `providers/content/illustrated_client.py` (`IllustratedHostClient.cached/generate`) | `kahani_client.py` |
| Runner-side prepare (same prompt and hashes on worker and host) | `providers/content/illustrated_runner.py` (`prepare_illustrated(GenerateIllustratedPlanRequest, *, max_chars)`) | `kahani_runner.py` |
| Wire messages | `host_runner_protocol.py`: `GenerateIllustratedPlanRequest` (operations `GenerateIllustratedPlanV1`, `PreflightIllustratedPlanV1`), `IllustratedBeforeInvocation` | `GenerateKahaniPlanRequest` |
| Host methods | `host_runner.py`: `generate_illustrated`, `cached_illustrated` | `generate_kahani`, `cached_kahani` |
| Routing and cache | `factory.py`: `ScriptOwnerRouter.generate_illustrated`, model `illustrated-routing-v1/<mode>/<owner>`, options-mismatch check | `generate_kahani` |
| Runner handlers | `host_claude_runner.run_illustrated_request`, `host_codex_runner.run_illustrated_request`, plus preflight dispatch | `run_kahani_request` |

Binding uses `illustrated.bind_illustrated_output`. A writer response that fails it is not accepted: the runner
returns `quality_rejected` with the raw draft, the client stores the rejection and the call counts against the shared
two-attempt allowance for that source packet. The repair messages from `validate_output` are what the operator or the
next approved attempt sees; no allowance is ever reset and an accepted call is never replayed (the cache is read first,
and the router receipt compares plan and options). Research (`research_sources`) accepts the Illustrated profile with the
standard preflight, as for Kahani.

### Deploy (the code is not live until these run; nothing here has been run)

1. Claude runner (user unit, no sudo; it imports code at start): `scripts/restart_stack.sh` from the dev worktree, or
   only `systemctl --user restart tubeforge-claude-runner`.
2. Worker and web: `scripts/restart_stack.sh` rebuilds the image and restarts `web`, `worker`, `scheduler` and
   `publisher-worker` (the client side of the new operation lives in the worker image).
3. Codex host runner (needs sudo; force-reinstall the wheel from the reviewed checkout, per `docs/deploy/codex-runner-runtime.md`):

```bash
cd /home/uditaswal/docker/tubeforge/tubeforge-dev   # the reviewed checkout containing this change
sudo /opt/tubeforge-codex-runner/venv/bin/pip install --force-reinstall --no-deps .
sudo chown -R root:root /opt/tubeforge-codex-runner/venv
sudo chmod -R go-w /opt/tubeforge-codex-runner/venv
sudo systemctl restart tubeforge-codex-runner.service   # restarting only the socket leaves the old code running
```

4. Check with the no-generation preflight (`PreflightIllustratedPlanV1`): a stale runner answers with an
   unsupported-operation failure and the worker refuses before any reservation ("redeploy the host wheel").
   The installed wheel must still hash-match `.agents/skills`.

### Schema and writer-specific checks

The plan models now come from `tubeforge.rendering.illustrated.schema` (`IllustratedPlan`, `IllustratedScene`,
re-exported by this module). Shape changes that follow from the swap: `plan.sources` is a list of
`{id, title, url}` objects (one per cited source, copied exactly from the packet) and `series_name` is `""` (not null)
when there is no series. The writer-specific checks stay here. They require 7–10 scenes, 80–150 narration words,
at least two dramatic scenes, and the exact image style suffix. Caption phrases consist of two nonempty Roman lines
separated by `|`, up to 24 characters per line. Narration is Devanagari; digits and punctuation are fine and at most
two Latin-letter words are allowed (`MAX_LATIN_WORDS`, enforced in the renderer schema and the writer check).

The prompt embeds the canonical `yt-script` resources using the existing wheel-aware resource loader and adds the
Hinglish editorial guidance in profile text. Hook craft, rhythm, visual content and source entailment need editorial
review. The validator checks structural and source-ID consistency.

### Source binding

`scene.source_ids` contains request IDs. `plan.sources` contains one `{id, title, url}` object per distinct
record cited by scenes, exactly as supplied.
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
  -m pytest -q tests/test_illustrated_writer.py tests/test_illustrated_runtime.py
```


## Automatic draft repair (5 Dec)

`validate_output` (and so `parse_plan` and `bind_illustrated_output`, in the runners and in the worker) first applies `auto_repair`, which fixes only
mechanical slips without another model call: caption phrases are cleaned of characters that break captions and re-wrapped into balanced two-line
phrases (each line at most 24 characters), and every `image_prompt` is made to end with the exact art-style suffix. Real problems (scene count,
narration script, sources, hooks, a prompt with no scene description, Devanagari captions, a word longer than 24 characters) are still rejected.
Found live: the first two Mahabharat drafts were rejected for exactly these two slips and each cost a live call. Runners import this code at start:
restart them after a change (`scripts/restart_stack.sh`).

## Diagnosing a stuck SQLite write lock (5 Dec)

Seen once: the worker idled while holding SQLite's write lock (kernel lock table showed the worker pid with a WRITE lock on `tubeforge.db-shm` range 120), so web writes such as login returned 500 and the worker's own claim query crashed with `database is locked`. A restart of the worker cleared it. Three offline reproductions did not leak the lock (a failed final stage, a slow render with a busy keepalive thread, repeated waiting-for-pictures back-offs), so the cause is not found yet. Next time, before restarting, dump every thread's stack: `docker compose kill -s SIGUSR1 worker` then `docker compose logs worker --since 2m` (the worker registers `faulthandler` on SIGUSR1). To find the holder: read `/proc/locks`, map the inode of `data/tubeforge.db-shm` to a pid (WRITE on range 120 is the WAL writer).
