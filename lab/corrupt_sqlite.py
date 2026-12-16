"""Generate the corrupt-SQLite scenario: the database file is damaged.

Usage: uv run python -m lab.corrupt_sqlite [OUTPUT_DIR]

Starts from the healthy baseline (lab.healthy), then overwrites random bytes of app.db
(seeded, so every run gives the same bytes). The first 100 bytes, the SQLite header,
are always overwritten, so the engine rejects the file. SHA256SUMS is left as the
healthy run wrote it. NOTE.txt says what a restore drill should report.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

from lab import healthy

NOTE_NAME = "NOTE.txt"
SEED = 5
HEADER_SIZE = 100
EXTRA_BYTES = 64

NOTE = """Scenario: corrupt SQLite database file.

app.db is corrupt and cannot be opened: random bytes were overwritten in the file,
including the SQLite header. The database engine reports "file is not a database".

A restore drill should report:
- app.db does not match its SHA-256 in SHA256SUMS;
- opening app.db with sqlite3 fails, so no table can be read;
- the backup must not be counted as restorable.
"""


def _corrupt(data: bytes) -> bytes:
    rng = random.Random(SEED)
    out = bytearray(data)
    positions = set(range(HEADER_SIZE))
    positions.update(rng.randrange(len(out)) for _ in range(EXTRA_BYTES))
    for pos in sorted(positions):
        # Always change the byte, so the damage is certain.
        out[pos] = (out[pos] + rng.randrange(1, 256)) % 256
    return bytes(out)


def generate(out_dir: Path) -> list[Path]:
    """Write the scenario into out_dir; return the files listed in the manifest."""
    out_dir = Path(out_dir)
    files = healthy.generate(out_dir)
    db = out_dir / healthy.DB_NAME
    db.write_bytes(_corrupt(db.read_bytes()))
    (out_dir / NOTE_NAME).write_text(NOTE, encoding="utf-8", newline="\n")
    return files


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0] if args else "corrupt-sqlite")
    files = generate(out)
    print(f"wrote {len(files)} files, {healthy.MANIFEST_NAME} and {NOTE_NAME} to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
