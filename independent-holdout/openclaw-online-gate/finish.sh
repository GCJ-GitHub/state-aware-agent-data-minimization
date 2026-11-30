#!/bin/sh
# Run after all sessions have a terminal record. Raw evidence stays in the local experiment profile.
set -eu
cd "$(dirname "$0")"
bin="${STUDY_NODE:-$HOME/.openclaw-local-qwen/runtime/bin/node}"
shasum -a 256 -c FREEZE.sha256
shasum -a 256 -c IMPLEMENTATION.sha256
"$bin" --disable-warning=ExperimentalWarning summary.mjs formal results
python3 report.py results
python3 matched.py results
python3 audit_private.py results
python3 verify.py results
python3 write_results.py results
python3 failures.py results
