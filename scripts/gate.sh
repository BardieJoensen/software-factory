#!/usr/bin/env bash
# The gate: every check a change must pass. See docs/GATE.md.
#
#   scripts/gate.sh        all tiers
#   scripts/gate.sh 1      one tier (1 static, 2 runner, 3 loop)
#
# A missing prerequisite stops the gate with exit 2. No tier is ever skipped:
# a skipped tier in a green run would look exactly like a pass.
set -euo pipefail
cd "$(dirname "$0")/.."

tier="${1:-all}"

need() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "gate: missing prerequisite: $1" >&2
    exit 2
  }
}

need_docker() {
  need docker
  docker info >/dev/null 2>&1 || {
    echo "gate: missing prerequisite: a running Docker daemon" >&2
    exit 2
  }
}

tier1() {
  echo "gate: tier 1 static"
  uv run ruff check .
  uv run ruff format --check .
  uv run pytest -q tests/static
  lab_tests
}

# The product's own tests, once the factory has written Python code in lab/.
lab_tests() {
  if git ls-files --cached --others --exclude-standard -- 'lab/*.py' | grep -q .; then
    echo "gate: the lab's own tests"
    uv run pytest -q lab
  else
    echo "gate: lab/ has no Python code yet"
  fi
}

tier2() {
  echo "gate: tier 2 runner"
  uv run pytest -q tests/runner
}

tier3() {
  echo "gate: tier 3 loop"
  uv run pytest -q tests/loop
}

need git
need uv
case "$tier" in
  1) tier1 ;;
  2) need_docker; tier2 ;;
  3) need_docker; tier3 ;;
  all) need_docker; tier1; tier2; tier3 ;;
  *) echo "usage: scripts/gate.sh [1|2|3]" >&2; exit 2 ;;
esac
echo "gate: green (tier $tier)"
