"""List the backup scenarios and build one.

Usage:
    uv run lab/cli.py list
    uv run lab/cli.py build NAME PATH
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import sys
from pathlib import Path

LAB_DIR = Path(__file__).resolve().parent
ROOT = LAB_DIR.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load(name: str, lab_dir: Path = LAB_DIR):
    if lab_dir == LAB_DIR:
        return importlib.import_module(f"lab.{name}")
    spec = importlib.util.spec_from_file_location(name, lab_dir / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def discover(lab_dir: Path = LAB_DIR) -> list[str]:
    """Names of the modules in lab_dir that define a callable generate()."""
    names = []
    for path in sorted(lab_dir.glob("*.py")):
        name = path.stem
        if name.startswith("_") or name == "cli":
            continue
        if callable(getattr(_load(name, lab_dir), "generate", None)):
            names.append(name)
    return names


def build(name: str, out_dir: str, lab_dir: Path = LAB_DIR) -> None:
    if name not in discover(lab_dir):
        raise KeyError(name)
    _load(name, lab_dir).generate(out_dir)


def main(argv: list[str] | None = None, lab_dir: Path = LAB_DIR) -> int:
    parser = argparse.ArgumentParser(prog="cli.py", description="Broken-backup scenarios")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list the scenarios")
    p = sub.add_parser("build", help="build a scenario into a directory")
    p.add_argument("name")
    p.add_argument("path")
    args = parser.parse_args(argv)
    if args.command == "list":
        for name in discover(lab_dir):
            print(name)
        return 0
    try:
        build(args.name, args.path, lab_dir)
    except KeyError:
        print(f"unknown scenario: {args.name}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
