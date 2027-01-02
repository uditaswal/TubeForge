#!/usr/bin/env bash
# On the GPU VM (as root): power off after IDLE_MIN (60) idle minutes (no GPU load, no download or install running).
idle=0
while sleep 60; do
  util=$(nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits | head -1)
  if [ "${util:-0}" -gt 3 ] || pgrep -x 'curl|pip|wget|ffmpeg' >/dev/null || { [ -e /tmp/keepalive ] && [ -n "$(find /tmp/keepalive -mmin -20)" ]; }; then idle=0; else idle=$((idle+1)); fi
  [ "$idle" -ge "${IDLE_MIN:-60}" ] && { logger "tubeforge idle stop"; shutdown -h now; }
done
