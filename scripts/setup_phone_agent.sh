#!/usr/bin/env bash
# One-time setup: keep a Claude Code Remote Control server for this checkout running, so videos can be asked
# for from the Claude app on a phone. Run it yourself, in a terminal, on the machine that renders.
#   scripts/setup_phone_agent.sh            set up (asks Claude's first-run questions, then installs the service)
#   scripts/setup_phone_agent.sh remove     stop and remove the service
# It opens no inbound port. It does not change the dashboard, publishing or any permission rule.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
unit="tubeforge-phone-agent.service"
unit_path="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$unit"

if [[ "${1:-}" == remove ]]; then
  systemctl --user disable --now "$unit" 2>/dev/null || true
  rm -f "$unit_path"
  systemctl --user daemon-reload
  echo "Removed $unit."
  exit 0
fi

claude_bin="${TUBEFORGE_CLAUDE_BIN:-$(command -v claude || true)}"
[[ -x "$claude_bin" ]] || { echo "Claude Code is not installed (no 'claude' on PATH)." >&2; exit 1; }
command -v script >/dev/null || { echo "'script' (package bsdutils or util-linux) is required." >&2; exit 1; }
[[ -t 0 ]] || { echo "Run this in a terminal: the first run asks questions." >&2; exit 1; }

cd "$repo"
cat <<EOF
Step 1 of 2: first run, in this terminal.
  - If it says you are not signed in, press Ctrl+C, run 'claude', type /login, then run this script again.
  - Answer y to "Trust this folder?" and "Enable Remote Control?".
  - When it shows the link or QR code, open it on your phone once, then press Ctrl+C here.
EOF
read -r -p "Press Enter to start. "
trap ':' INT
"$claude_bin" remote-control --name TubeForge || true
trap - INT
read -r -p "Did your phone connect? Install the always-on service now? [y/N] " answer
[[ "$answer" == [yY] ]] || { echo "Nothing installed."; exit 0; }

mkdir -p "$(dirname "$unit_path")"
# 'script' gives the server the terminal it expects. PATH is saved so the agent finds codex, node and docker.
cat >"$unit_path" <<EOF
[Unit]
Description=TubeForge phone agent (Claude Code Remote Control)
After=network-online.target

[Service]
WorkingDirectory=$repo
Environment="PATH=$PATH"
ExecStart=$(command -v script) -qfec "$claude_bin remote-control --name TubeForge" /dev/null
Restart=always
RestartSec=60

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now "$unit"
if [[ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]]; then
  echo "To keep it running after you log out: sudo loginctl enable-linger $USER"
fi
echo "Installed. Status: systemctl --user status $unit"
