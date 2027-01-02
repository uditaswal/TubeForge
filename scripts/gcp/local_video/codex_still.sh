#!/usr/bin/env bash
# One still from Codex's image tool. usage: codex_still.sh OUT.png PROMPT_FILE [reference.png ...]
set -euo pipefail
out=$(realpath -m "$1"); prompt=$(cat "$2"); shift 2
work=$(mktemp -d "${TMPDIR:-$HOME/tmp}/codex-still.XXXXXX")
args=(exec --skip-git-repo-check -s read-only --ephemeral -C "$work")
for ref in "$@"; do args+=("--image=$(realpath "$ref")"); done
log="$out.codex.log"
timeout 900 codex "${args[@]}" -- "Generate exactly one image with your image generation tool. Do not save, copy or write any file. No text, watermark or logo in the image.
$prompt" </dev/null >"$log" 2>&1 || true
rm -rf "$work"
sid=$(grep -oiE 'session id: *[0-9a-f-]+' "$log" | head -1 | awk '{print $NF}')
pic=$(ls -t "$HOME/.codex/generated_images/$sid/"*.png | head -1)
cp "$pic" "$out"; echo "$out"
