#!/usr/bin/env bash
# Install the Codex runner as a USER service (no sudo), like the Claude runner. After this, deploying a runner change is `scripts/restart_stack.sh`.
#   scripts/install_codex_user_runner.sh
# What it does: private state dir ~/.local/share/tubeforge-codex (0700), a copy of your Codex login (~/.codex/auth.json, 0600; never printed) for the runner's own Codex home,
# the two user units, and `systemctl --user enable --now` of the socket at data/run/codex/codex.sock. It does not touch the root-owned system runner or the worker config.
# It also points pipeline.codex.socket_path in config/production.yaml at the new socket; then run scripts/restart_stack.sh (docs/deploy/codex-runner-user.md).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ "$(basename "$ROOT")" = "tubeforge-dev" ] || { echo "run this from the dev worktree (tubeforge-dev), not $ROOT" >&2; exit 1; }
STATE="$HOME/.local/share/tubeforge-codex"
install -d -m 0700 "$STATE" "$STATE/.codex" "$ROOT/data/run/codex"
if [ -f "$HOME/.codex/auth.json" ]; then
  cmp -s "$HOME/.codex/auth.json" "$STATE/.codex/auth.json" 2>/dev/null || install -m 0600 "$HOME/.codex/auth.json" "$STATE/.codex/auth.json"
else
  echo "no ~/.codex/auth.json: log in with the Codex CLI first (codex login), then re-run" >&2; exit 1
fi
UNITS="$HOME/.config/systemd/user"
install -d -m 0755 "$UNITS"
install -m 0644 "$ROOT/docs/deploy/user/tubeforge-codex-runner.socket" "$ROOT/docs/deploy/user/tubeforge-codex-runner.service" "$UNITS/"
systemctl --user daemon-reload
systemctl --user enable --now tubeforge-codex-runner.socket
systemctl --user --no-pager status tubeforge-codex-runner.socket | head -5
echo "socket: $ROOT/data/run/codex/codex.sock"
# Point the worker at the user runner's socket (the data directory is already bind-mounted into the worker). Only changes the line when it still names the system socket.
CFG="$ROOT/config/production.yaml"
if grep -q 'socket_path: "/run/tubeforge-codex/codex.sock"' "$CFG"; then
  sed -i 's#socket_path: "/run/tubeforge-codex/codex.sock"#socket_path: "/app/data/run/codex/codex.sock"#' "$CFG"
  echo "config/production.yaml: pipeline.codex.socket_path now /app/data/run/codex/codex.sock (commit it; revert the line to go back to the system runner)"
fi
echo "next: scripts/restart_stack.sh (recreates the worker with the new config and restarts this runner), then scripts/check_runners.py"
