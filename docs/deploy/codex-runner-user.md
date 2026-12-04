# Codex runner as a user service (no sudo)

The root-owned system runner (`codex-runner-runtime.md`) needs sudo for every code change. This is the alternative the operator chose on 4 Dec: the same runner code, run by the operator's own account like the Claude runner.

**What changes**
- Code: `python -m tubeforge.host_codex_runner` from the dev checkout (`PYTHONPATH=src`). Deploying a runner change is `scripts/restart_stack.sh` (it restarts the user unit). No wheel, no sudo.
- Socket: `data/run/codex/codex.sock` (0600, inside the data directory the worker already mounts); `pipeline.codex.socket_path` becomes `/app/data/run/codex/codex.sock`.
- State: `~/.local/share/tubeforge-codex` (0700): the runner's own Codex home with a copy of your Codex login, and its invocation-count database. The pinned Codex runtime under `/opt/tubeforge-codex-runner/codex-runtime` (root-owned, read-only) is reused unchanged.
- Env: `TUBEFORGE_CODEX_RUNNER_ROOT` (state directory) and `TUBEFORGE_CODEX_RUNTIME`; defaults are the system service's paths, so the root-owned install keeps working.

**What is kept**: the request schema, the worker-UID check, `bubblewrap` around every `codex exec` (read-only workspace, no home directory, only the runner's Codex home), one attempt counted per request, `NoNewPrivileges`, a private `/tmp`, a read-only filesystem except the state directory.

**What is given up (the reason for the sudo before)**: the runner's own Python process now runs as your account from a checkout you can edit, so anything that can write to your checkout or home could change what runs with Codex's login. The sandboxed `codex exec` is unchanged. The host-side invocation counter starts empty (the worker's durable two-attempt allowance is unchanged and still stops a third call). Your ChatGPT login is copied into the runner's home (0600, never printed).

**Switch** (once): `scripts/install_codex_user_runner.sh`, then `scripts/restart_stack.sh`, then `scripts/check_runners.py` (expects MATCH for both). **Go back**: set the `socket_path` line in `config/production.yaml` back to `/run/tubeforge-codex/codex.sock`, `systemctl --user disable --now tubeforge-codex-runner.socket`, restart the stack; the system runner is still installed.
