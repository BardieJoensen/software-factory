#!/usr/bin/env bash
# Prove the gate can fail: inject each known-bad input from docs/GATE.md into a
# scratch copy of the repository and require the gate to reject it.
set -euo pipefail
cd "$(dirname "$0")/.."
exec uv run python scripts/gate_selftest.py "$@"
