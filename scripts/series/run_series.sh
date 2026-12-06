#!/bin/bash
# Run a whole series unattended, one episode at a time (only one heavy job at once).
#   scripts/series/run_series.sh mahabharata 1 6
# For each episode: wait until its stills exist (draw them first with make_stills / run_episode), then run every remaining stage.
# A failed episode is logged (epNN/run.log) and the loop continues. Never publishes.
set -u
SERIES=${1:?series name, e.g. mahabharata}; FIRST=${2:-1}; LAST=${3:-6}
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$ROOT"
export PYTHONPATH=src TMPDIR=${TMPDIR:-$HOME/tmp}
PY=${PYTHON:-.venv-benchmark/bin/python}
MODEL=$(dirname "$(ls data/benchmark/models/models--Systran--faster-whisper-small/snapshots/*/model.bin | head -1)")
for n in $(seq "$FIRST" "$LAST"); do
  D=$(printf "data/series/%s/ep%02d" "$SERIES" "$n")
  need=$($PY -c "import json;print(len(json.load(open('$D/episode.json'))['stills']))")
  echo "== ep$n waiting for $need stills $(date +%T)"
  until [ "$(ls $D/stills/*.png 2>/dev/null | wc -l)" -ge "$need" ] && ! pgrep -f "[s]cripts.series.make_stills $D" >/dev/null; do sleep 20; done
  nice -n 10 $PY -m scripts.series.run_episode "$D" --model "$MODEL" > "$D/run.log" 2>&1
  echo "ep$n exit $? $(date +%T)"; tail -3 "$D/run.log" | cut -c1-200
done
echo SERIES_DONE "$(date +%T)"
