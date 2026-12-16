"""Generate the modified-file scenario: a text file changed after the hash list was written.

Usage: uv run python -m lab.modified_file [OUTPUT_DIR]

Starts from the healthy baseline (lab.healthy), then edits notes/note1.txt. SHA256SUMS
is left as the healthy run wrote it, so the file no longer matches its recorded hash.
NOTE.txt says what a restore drill should report.
"""

from __future__ import annotations

import sys
from pathlib import Path

from lab import healthy

NOTE_NAME = "NOTE.txt"
MODIFIED_FILE = "notes/note1.txt"
APPENDED = "this line was added after SHA256SUMS was written\n"

NOTE = """Scenario: file modified after the hash list was written.

notes/note1.txt was modified after SHA256SUMS was generated. Its content no longer
matches the hash recorded in SHA256SUMS: hash mismatch.

A restore drill should report:
- notes/note1.txt does not match its SHA-256 in SHA256SUMS (hash mismatch);
- every other file still matches;
- the backup must not be counted as restorable, because the file may be corrupt
  or have been changed without authorization.
"""


def generate(out_dir: Path) -> list[Path]:
    """Write the scenario into out_dir; return the files listed in the manifest."""
    out_dir = Path(out_dir)
    files = healthy.generate(out_dir)
    target = out_dir / MODIFIED_FILE
    with target.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(APPENDED)
    (out_dir / NOTE_NAME).write_text(NOTE, encoding="utf-8", newline="\n")
    return files


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0] if args else "modified-file")
    files = generate(out)
    print(f"wrote {len(files)} files, {healthy.MANIFEST_NAME} and {NOTE_NAME} to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
