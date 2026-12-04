#!/usr/bin/env bash
# Reinstall the root-owned Codex runner wheel from the committed dev checkout and restart it (needs sudo: the runner is a root-owned, sandboxed service on purpose).
#   scripts/deploy_codex_runner.sh
# Installs `git archive HEAD` of the dev worktree (committed code only, never uncommitted edits), then checks that the runner now matches the worker's prompt.
# Reviewed steps: docs/deploy/codex-runner-runtime.md. Run it after any change to the Kahani prompt, schema or request contract.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ "$(basename "$ROOT")" = "tubeforge-dev" ] || { echo "run this from the dev worktree (tubeforge-dev), not $ROOT" >&2; exit 1; }
VENV=/opt/tubeforge-codex-runner/venv
[ -x "$VENV/bin/pip" ] || { echo "no $VENV: install the runner first (docs/deploy/codex-runner-runtime.md)" >&2; exit 1; }
export TMPDIR="${TUBEFORGE_TMPDIR:-$HOME/tmp}"; mkdir -p "$TMPDIR"
SRC="$(mktemp -d "$TMPDIR/codex-runner-src.XXXXXX")"
trap 'rm -rf "$SRC"' EXIT
git -C "$ROOT" archive HEAD | tar -x -C "$SRC"
echo "installing commit: $(git -C "$ROOT" log -1 --oneline)"
sudo "$VENV/bin/pip" install --force-reinstall --no-deps "$SRC"
sudo chown -R root:root "$VENV"
sudo chmod -R go-w "$VENV"
sudo systemctl restart tubeforge-codex-runner.service
sleep 3
PY="${TUBEFORGE_PYTHON:-$ROOT/../Youtube_Video_Producer/.venv-benchmark/bin/python}"
cd "$ROOT" && PYTHONPATH=src "$PY" scripts/check_runners.py || echo "WARNING: a runner still differs from the worker; see above" >&2
