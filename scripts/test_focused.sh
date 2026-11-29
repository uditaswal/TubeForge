#!/usr/bin/env bash
# Require explicit test paths so ordinary development cannot accidentally run the entire suite.
set -euo pipefail
if (($# == 0)); then
    echo 'Usage: scripts/test_focused.sh tests/test_example.py [more pytest arguments]' >&2
    exit 2
fi
if [[ "$1" != tests/* ]]; then
    echo 'First argument must be an explicit path under tests/.' >&2
    exit 2
fi
if [[ "$1" == tests/ ]]; then
    echo 'Select a narrower test path; tests/ runs the entire suite.' >&2
    exit 2
fi
exec scripts/with_disk_tmp.sh "${PYTHON:-python3}" -m pytest --durations=10 "$@"
