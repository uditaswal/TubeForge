#!/usr/bin/env bash
# On the GPU VM: run the jobs in queue.txt one at a time ("model shot tag [options]"). Finished tags are skipped, so it is safe to restart.
cd "$HOME/aivid" || exit 1
curl -s -m 5 http://127.0.0.1:8188/system_stats >/dev/null || {
  (cd "$HOME/ComfyUI" && nohup "$HOME/wan/venv/bin/python" main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch >> "$HOME/aivid/comfy.log" 2>&1 &)
  sleep 60; }
n=1
while line=$(sed -n "${n}p" queue.txt) && [ -n "$line" ]; do
  read -r model shot tag opts <<<"$line"
  if [ ! -s "out/$tag.mp4" ]; then
    echo "$(date -u +%T) start $tag"
    # shellcheck disable=SC2086
    "$HOME/wan/venv/bin/python" vm_comfy.py "$model" "$shot" "$tag" $opts 2>&1 | tail -20
    echo "$(date -u +%T) end $tag"
  fi
  n=$((n+1))
done
echo QUEUE_DONE
