#!/usr/bin/env bash
# On the GPU VM: install the prompt harness. Safe to run again.
#   Ollama (chat/code models) + Open WebUI + ComfyUI as services, OpenCode, Codex CLI, Claude Code, Tailscale (installed, not logged in).
# Nothing here logs in anywhere or copies a credential. Every web service listens on 127.0.0.1 only.
set -uo pipefail
me=$(id -un)
say() { echo "== $(date -u +%T) $*"; touch /tmp/keepalive; }

say ollama
command -v ollama >/dev/null || curl -fsSL https://ollama.com/install.sh | sh
sudo mkdir -p /etc/systemd/system/ollama.service.d
printf '[Service]\nEnvironment=OLLAMA_CONTEXT_LENGTH=32768\nEnvironment=OLLAMA_KEEP_ALIVE=5m\n' | sudo tee /etc/systemd/system/ollama.service.d/tubeforge.conf >/dev/null
sudo systemctl daemon-reload && sudo systemctl enable --now ollama && sudo systemctl restart ollama

say tailscale
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh

say "open webui"
[ -x "$HOME/webui/bin/open-webui" ] || { python3 -m venv "$HOME/webui" || { sudo apt-get install -y -qq python3-venv && python3 -m venv "$HOME/webui"; }; "$HOME/webui/bin/pip" install -q open-webui; }

say node
if ! "$HOME/.local/node/bin/node" -v >/dev/null 2>&1; then
  v=$(curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt | grep -o 'node-v22[^ ]*-linux-x64.tar.xz' | head -1)
  mkdir -p "$HOME/.local/node" && curl -fsSL "https://nodejs.org/dist/latest-v22.x/$v" | tar -xJ -C "$HOME/.local/node" --strip-components=1
fi
export PATH="$HOME/.local/node/bin:$HOME/.local/bin:$HOME/.opencode/bin:$PATH"
grep -q 'tubeforge harness path' "$HOME/.bashrc" || echo 'export PATH="$HOME/.local/node/bin:$HOME/.local/bin:$HOME/.opencode/bin:$PATH" # tubeforge harness path' >> "$HOME/.bashrc"

say "coding agents"
command -v codex >/dev/null || npm install -g --silent @openai/codex
command -v claude >/dev/null || curl -fsSL https://claude.ai/install.sh | bash
command -v opencode >/dev/null || curl -fsSL https://opencode.ai/install | bash

say "comfy mcp"
[ -x "$HOME/comfymcp/bin/comfy-mcp" ] || { python3 -m venv "$HOME/comfymcp" && "$HOME/comfymcp/bin/pip" install -q comfy-mcp; }

say services
pkill -f '^[^ ]*python main.py --listen 127.0.0.1 --port 8188' || true
unit() { # unit NAME DIR COMMAND
  printf '[Unit]\nDescription=tubeforge %s\nAfter=network-online.target\n[Service]\nUser=%s\nWorkingDirectory=%s\nExecStart=%s\nRestart=on-failure\n[Install]\nWantedBy=multi-user.target\n' "$1" "$me" "$2" "$3" | sudo tee "/etc/systemd/system/tf-$1.service" >/dev/null
}
unit comfyui "$HOME/ComfyUI" "$HOME/wan/venv/bin/python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch"
unit webui "$HOME" "$HOME/webui/bin/open-webui serve --host 127.0.0.1 --port 3000"
sudo install -m 755 "$HOME/aivid/vm_idle_stop.sh" /usr/local/sbin/tubeforge-idle-stop
printf '[Unit]\nDescription=tubeforge idle power off\n[Service]\nExecStart=/usr/local/sbin/tubeforge-idle-stop\nRestart=always\n[Install]\nWantedBy=multi-user.target\n' | sudo tee /etc/systemd/system/tf-idle.service >/dev/null
sudo systemctl stop tubeforge-idle 2>/dev/null || true
sudo systemctl daemon-reload && sudo systemctl enable --now tf-comfyui tf-webui tf-idle

say "tailscale helper"
cat > "$HOME/tailscale-enable.sh" <<'E'
#!/usr/bin/env bash
# Run once, yourself. It prints a login link; first turn on MagicDNS and HTTPS certificates in the Tailscale admin console.
set -e
sudo tailscale up
sudo tailscale serve --bg --https=443 http://127.0.0.1:3000
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8188
sudo tailscale serve status
E
chmod +x "$HOME/tailscale-enable.sh"

say versions
ollama --version; tailscale version | head -1; node -v; codex --version; claude --version; opencode --version; "$HOME/webui/bin/pip" show open-webui 2>/dev/null | grep -i '^version'
echo INSTALL_DONE
