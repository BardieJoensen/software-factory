#!/usr/bin/env bash
# Start the runner with its settings from a private env file.
#
#   scripts/runner.sh
#
# The file (default ~/.config/software-factory/runner.env) holds FACTORY_OWNER,
# RUNNER_SECRET, RUNNER_REMOTE and the tokens. It must be readable by you only.
# Values are never printed.
set -euo pipefail
cd "$(dirname "$0")/.."

file="${RUNNER_ENV_FILE:-$HOME/.config/software-factory/runner.env}"
if [ ! -r "$file" ]; then
  echo "runner: cannot read the env file $file" >&2
  exit 2
fi
mode="$(stat -c %a "$file")"
if (( (8#$mode) & 8#077 )); then
  echo "runner: $file is accessible to group or others (mode $mode); run: chmod 600 $file" >&2
  exit 2
fi

set -a
# shellcheck disable=SC1090
. "$file"
set +a
exec uv run python -m factory.runner
