# Testing layout

Where tests live, how to run one, and where experiments belong. The workflow
commands are in [test-workflow](test-workflow.md); this note is the layout.

## Where things go

`tests/` is flat. Each file is `tests/test_<area>.py` and the name says what
it covers. Do not create `tests/unit/` or `tests/integration/`: the existing
suite does not use them.

| Kind | Name pattern | What it proves | Examples |
| --- | --- | --- | --- |
| Unit | `test_<area>.py` | One module, with fakes or pure functions. Most of the suite. | `test_safe_clean.py`, `test_batch_plans.py` |
| HTTP API | `test_<area>_api.py` | Routes through the app with a temporary database. | `test_live_api.py`, `test_clips_api.py` |
| Integration | `test_<area>_integration.py`, `test_offline_integration.py` | Several components together, still with fakes for providers. | `test_batch_studio_integration.py` |
| Real local tools | `test_real_*.py` | Real FFmpeg, Piper, Codex or a local model. Skipped when the tool or its environment variable is missing. | `test_real_local_smoke.py` (skips without Piper), `test_real_ollama_content.py` (needs `TUBEFORGE_SMOKE_OLLAMA_URL`) |
| Real render | marked `@pytest.mark.real_render` | HyperFrames renders. Slow. | the seven marked tests in `test_hyperframes_proto.py` |
| Live code | `test_live_*.py`, `test_youtube_live_source.py` | Live-capture code against fakes and recorded inputs. No real stream is opened here. | `test_live_recorder.py` |

Subfolders:

- `tests/clips/` has its own `conftest.py` that isolates the clip environment
  (lock folder, no paid provider keys). `tests/test_clips_boundary.py` enforces
  that `src/tubeforge/clips/` imports nothing else from TubeForge.
- `tests/fixtures/` holds static inputs (script JSON and plans). Read
  them; never write to them.
- `tests/live_media.py` and `tests/conftest.py` are helpers, not tests. Helpers
  do not start with `test_`.

Real-tool and live tests use the pattern above; they are not run by default
because they need tools, time or hardware. Use `-m "not real_render"` to skip
the renders in a file that has them.

## Running one file

Run only the file that covers your change:

```sh
scripts/test_focused.sh tests/test_safe_clean.py
```

`scripts/test_focused.sh` refuses `tests/` and any path not under `tests/`, so an
accidental full run is not possible through it. It runs pytest through
`scripts/with_disk_tmp.sh` and reports the ten slowest tests. Extra pytest
arguments go after the path, for example `-k name` or `-m "not real_render"`.

The equivalent direct command, with the project environment that has the
renderer dependencies:

```sh
TMPDIR=$HOME/tmp PYTHONPATH=src /home/uditaswal/docker/tubeforge/Youtube_Video_Producer/.venv-benchmark/bin/python -m pytest tests/test_safe_clean.py -q
```

Use the venv path shown in your checkout (`.venv-benchmark/bin/python`). Run
heavy files (media, browser, real render) one at a time and check memory
pressure first (AGENTS.md, "Process hygiene").

## The full suite

Do not run the full suite by default. It takes about 18 minutes and is run once
at an integration or release checkpoint, in the background:

```sh
scripts/with_disk_tmp.sh python3 -m pytest --durations=25
```

## Temporary files

- `TMPDIR` is `$HOME/tmp` (or `data/tmp` inside a container). Never `/tmp`,
  which is a small RAM-backed tmpfs on this host. `scripts/with_disk_tmp.sh`
  sets it for you.
- A test writes only to `tmp_path` or to a folder a fixture points at under
  `tmp_path`. It must not write to the repository, to `data/`, or to the real
  home folder. `tests/conftest.py` already sends logs to a temporary folder.
- A test must never reach a paid provider. Keys are removed by fixtures
  (see `tests/clips/conftest.py`) or the test uses a fake.

## Proof and render experiments belong in scripts/

Tests check behaviour that should not change. Experiments that produce media for
a person to look at do not belong in `tests/`:

- Renders, proofs, benchmarks, and one-off comparisons go in `scripts/` (for
  example `scripts/viral_proof/`, `scripts/benchmark_*.py`,
  `scripts/kahani_render_*.py`) and write to an ignored output folder.
- A test may import a pure function from such a script to check its logic, but
  it must not run the render or write its outputs.
- Visual and audio judgement is made from the artifact itself (contact sheet,
  listening notes, measurements), as AGENTS.md requires. A passing test is not
  that judgement.

See [scripts index](../scripts/README.md) for what each script does and
[data protection](data-protection.md) for where its output may be deleted from.
