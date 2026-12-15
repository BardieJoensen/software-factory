#!/usr/bin/env bash
# What the factory did, per task and in total, from the runner's record (S08).
#
#   scripts/factory-metrics.sh [--out docs/METRICS.md]
#
# Reads the store in RUNNER_HOME (default ~/.local/share/software-factory/runner).
set -euo pipefail
cd "$(dirname "$0")/.."
exec uv run python -m factory.runner.metrics "$@"
