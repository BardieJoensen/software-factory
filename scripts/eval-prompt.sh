#!/usr/bin/env bash
# Measure the refine prompt on the real models. Needs a model server; not part of the gate.
set -euo pipefail
cd "$(dirname "$0")/.."
exec uv run python scripts/eval_prompt.py "$@"
