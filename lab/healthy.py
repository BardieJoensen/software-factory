"""Generate the healthy baseline backup scenario.

Usage: uv run python -m lab.healthy [OUTPUT_DIR]

The output directory holds a SQLite database, its SQL dump, some text files and a
SHA-256 manifest. The content is fixed, so every run produces the same bytes.
"""

from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path

DB_NAME = "app.db"
DUMP_NAME = "app.sql"
MANIFEST_NAME = "SHA256SUMS"

SCHEMA = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL
);
"""

CITIES = ["Oslo", "Bergen", "Trondheim", "Stavanger", "Tromso"]
ITEMS = ["widget", "gadget", "gizmo", "sprocket"]


def _text_files() -> dict[str, str]:
    files = {"README.txt": "Healthy backup sample.\nEvery file is listed in SHA256SUMS.\n"}
    for n in range(1, 4):
        lines = [f"note {n} line {i}: the quick brown fox" for i in range(1, 41)]
        files[f"notes/note{n}.txt"] = "\n".join(lines) + "\n"
    return files


def _build_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO customers VALUES (?, ?, ?)",
            [(i, f"Customer {i:02d}", CITIES[i % len(CITIES)]) for i in range(1, 21)],
        )
        conn.executemany(
            "INSERT INTO orders VALUES (?, ?, ?, ?)",
            [(i, i % 20 + 1, ITEMS[i % len(ITEMS)], i % 5 + 1) for i in range(1, 101)],
        )
        conn.commit()
    finally:
        conn.close()


def _dump_db(db: Path, dump: Path) -> None:
    conn = sqlite3.connect(db)
    try:
        text = "".join(f"{line}\n" for line in conn.iterdump())
    finally:
        conn.close()
    dump.write_text(text, encoding="utf-8", newline="\n")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(out_dir: Path) -> list[Path]:
    """Write the scenario into out_dir (created if missing); return the files in the manifest."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    db, dump = out_dir / DB_NAME, out_dir / DUMP_NAME
    db.unlink(missing_ok=True)
    _build_db(db)
    _dump_db(db, dump)
    for name, content in _text_files().items():
        target = out_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
    files = sorted(
        (p for p in out_dir.rglob("*") if p.is_file() and p.name != MANIFEST_NAME),
        key=lambda p: p.relative_to(out_dir).as_posix(),
    )
    manifest = "".join(f"{sha256_file(p)}  {p.relative_to(out_dir).as_posix()}\n" for p in files)
    (out_dir / MANIFEST_NAME).write_text(manifest, encoding="utf-8", newline="\n")
    return files


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0] if args else "healthy-backup")
    files = generate(out)
    print(f"wrote {len(files)} files and {MANIFEST_NAME} to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
