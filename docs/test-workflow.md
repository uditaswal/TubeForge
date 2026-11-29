# Test workflow

During development, select the test files covering the change:

```sh
scripts/test_focused.sh tests/test_example.py
```

Pass further pytest arguments after the first test path. The command reports the ten slowest tests. The `real_render` marker identifies the seven HyperFrames real-render checks; use `-m "not real_render"` when running that file without renders, and run the marked checks at an integration checkpoint. Select media and browser tests explicitly when their behavior is affected; do not assume an arbitrary focused selection proves the full suite. For an integration or release checkpoint, run the full suite once with `scripts/with_disk_tmp.sh python3 -m pytest --durations=25`, using the project environment appropriate to the tests. Check host memory pressure and other heavy jobs first as required by AGENTS.md. The overnight supervisor retains its full-suite acceptance gate and now reports its slowest 25 tests.

The sparse FFmpeg integration tests share a module-scoped synthetic source while retaining per-test outputs. The focused sparse-input module passed (17 tests); timing was recorded with `--durations=10`.
