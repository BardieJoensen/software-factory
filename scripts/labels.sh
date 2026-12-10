#!/usr/bin/env bash
# Create or update the state labels on GitHub from factory/labels.json.
# Safe to run again: existing labels are updated, nothing is deleted.
#
#   scripts/labels.sh                 the repository of this clone
#   scripts/labels.sh owner/name      another repository
set -euo pipefail
cd "$(dirname "$0")/.."

repo="${1:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}"

uv run python - "$repo" <<'PY'
import json
import subprocess
import sys

repo = sys.argv[1]
for label in json.load(open("factory/labels.json")):
    subprocess.run(
        ["gh", "label", "create", label["name"], "--repo", repo, "--force",
         "--color", label["color"], "--description", label["description"]],
        check=True,
    )
    print(f"{repo}: {label['name']}")
PY
