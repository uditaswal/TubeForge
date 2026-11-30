#!/usr/bin/env bash
# Code graph of src/tubeforge (graphify, structural only: no model calls, no tokens, about 1-2 minutes).
#
#   scripts/code_graph.sh explain "PipelineOrchestrator"     what a symbol is and what touches it
#   scripts/code_graph.sh path "build_batch_request" "KahaniLocalProducer"   shortest dependency path
#   scripts/code_graph.sh query "voice" --budget 1500        keyword traversal (noisy; prefer explain/path)
#   scripts/code_graph.sh build                              rebuild docs/code-graph/graph.json.gz and the stamp
#
# The committed graph is docs/code-graph/graph.json.gz (the unpacked 8 MB file lives in git-ignored graphify-out/).
# Read docs/code-graph/CODE_MAP.md first: it answers most "where is X" questions without opening this at all.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
GZ=docs/code-graph/graph.json.gz
JSON=graphify-out/graph.json
cmd="${1:-}"; shift || true

unpack() {
  mkdir -p graphify-out
  if [ ! -f "$JSON" ] || [ "$GZ" -nt "$JSON" ]; then gzip -dc "$GZ" > "$JSON"; fi
}

case "$cmd" in
  explain|path|query)
    unpack
    exec graphify "$cmd" "$@" --graph "$JSON" ;;
  build)
    BIN="$(command -v graphify)" || { echo "graphify is not installed (uv tool install graphifyy)" >&2; exit 1; }
    PY="$(head -1 "$BIN" | tr -d '#!')"
    mkdir -p graphify-out docs/code-graph
    ROOT="$ROOT" "$PY" - <<'PYEOF'
import json, os, subprocess, datetime
from pathlib import Path
from graphify.detect import detect
from graphify.extract import collect_files, extract
from graphify.build import build_from_json
from graphify.cluster import cluster
from graphify.export import to_json

root = Path(os.environ["ROOT"])
src = (root / "src" / "tubeforge").resolve()
code = []
for f in detect(src)["files"].get("code", []):
    code.extend(collect_files(Path(f)) if Path(f).is_dir() else [Path(f)])
result = extract(code, cache_root=root / "graphify-out", root=src)
result.setdefault("hyperedges", [])
graph = build_from_json(result, root=str(src), directed=False)
communities = cluster(graph)
to_json(graph, communities, str(root / "graphify-out" / "graph.json"))
stamp = {
    "built": datetime.date.today().isoformat(),
    "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip(),
    "files": len(code), "nodes": graph.number_of_nodes(), "edges": graph.number_of_edges(), "communities": len(communities),
}
(root / "docs" / "code-graph" / "STAMP.json").write_text(json.dumps(stamp, indent=2) + "\n")
print(stamp)
PYEOF
    rm -rf src/tubeforge/graphify-out
    gzip -9 -c "$JSON" > "$GZ"
    echo "wrote $GZ ($(du -k "$GZ" | cut -f1) KB). Update the date line in AGENTS.md if you commit it." ;;
  *)
    sed -n 2,11p "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
