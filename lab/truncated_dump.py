"""Generate the truncated-dump scenario: the database dump is cut off halfway.

Usage: uv run python -m lab.truncated_dump [OUTPUT_DIR]

Starts from the healthy baseline (lab.healthy), then cuts app.sql to half its size.
SHA256SUMS is left as the healthy run wrote it, so it still lists the digest of the
full dump. NOTE.txt says what a restore drill should report.
"""

from __future__ import annotations

import sys
from pathlib import Path

from lab import healthy

NOTE_NAME = "NOTE.txt"

NOTE = """Scenario: truncated database dump.

app.sql is truncated: it was cut off halfway, at about half the size of a healthy
dump. It ends in the middle of the data and has no closing COMMIT.

A restore drill should report:
- app.sql does not match its SHA-256 in SHA256SUMS;
- loading app.sql fails or is incomplete (the orders table is missing rows,
  and the transaction is never committed);
- the backup must not be counted as restorable.
"""


def generate(out_dir: Path) -> list[Path]:
    """Write the scenario into out_dir; return the files listed in the manifest."""
    out_dir = Path(out_dir)
    files = healthy.generate(out_dir)
    dump = out_dir / healthy.DUMP_NAME
    data = dump.read_bytes()
    dump.write_bytes(data[: len(data) // 2])
    (out_dir / NOTE_NAME).write_text(NOTE, encoding="utf-8", newline="\n")
    return files


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0] if args else "truncated-dump")
    files = generate(out)
    print(f"wrote {len(files)} files, {healthy.MANIFEST_NAME} and {NOTE_NAME} to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
