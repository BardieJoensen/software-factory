"""Generate the empty-dump backup scenario.

Usage: uv run python -m lab.empty_dump [OUTPUT_DIR]

Starts from the healthy baseline, then truncates the SQL dump to zero bytes. The
manifest is rewritten to match, so the backup looks successful: every checksum
verifies. Only a restore drill that looks at the content can notice the dump holds
no data. SCENARIO_NOTE.txt says what the drill should report.
"""

from __future__ import annotations

import sys
from pathlib import Path

from lab.healthy import DUMP_NAME, MANIFEST_NAME, sha256_file
from lab.healthy import generate as generate_healthy

NOTE_NAME = "SCENARIO_NOTE.txt"
NOTE = (
    "Scenario: empty database dump.\n"
    f"The backup is technically successful, but {DUMP_NAME} is empty (0 bytes)"
    " and contains no data.\n"
    "Every checksum in SHA256SUMS verifies. A restore drill should report the empty dump.\n"
)


def generate(out_dir: Path) -> list[Path]:
    """Write the scenario into out_dir; return the files in the manifest."""
    out_dir = Path(out_dir)
    generate_healthy(out_dir)
    (out_dir / DUMP_NAME).write_bytes(b"")
    (out_dir / NOTE_NAME).write_text(NOTE, encoding="utf-8", newline="\n")
    files = sorted(
        (p for p in out_dir.rglob("*") if p.is_file() and p.name != MANIFEST_NAME),
        key=lambda p: p.relative_to(out_dir).as_posix(),
    )
    manifest = "".join(f"{sha256_file(p)}  {p.relative_to(out_dir).as_posix()}\n" for p in files)
    (out_dir / MANIFEST_NAME).write_text(manifest, encoding="utf-8", newline="\n")
    return files


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0] if args else "empty-dump-backup")
    files = generate(out)
    print(f"wrote {len(files)} files and {MANIFEST_NAME} to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
