import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lab import cli  # noqa: E402


def test_discover_finds_scenarios():
    names = cli.discover()
    assert "healthy" in names
    assert "cli" not in names


def test_discover_skips_modules_without_generate(tmp_path):
    (tmp_path / "good.py").write_text("def generate(out_dir):\n    pass\n")
    (tmp_path / "bad.py").write_text("X = 1\n")
    assert cli.discover(tmp_path) == ["good"]


def test_list_prints_names(capsys):
    assert cli.main(["list"]) == 0
    assert "healthy" in capsys.readouterr().out.split()


def test_build_populates_path(tmp_path):
    out = tmp_path / "out"
    assert cli.main(["build", "healthy", str(out)]) == 0
    assert any(out.iterdir())


def test_build_calls_generate(tmp_path):
    (tmp_path / "demo.py").write_text(
        "from pathlib import Path\n"
        "def generate(out_dir):\n"
        "    Path(out_dir).mkdir()\n"
        "    (Path(out_dir) / 'f').write_text('x')\n"
    )
    out = tmp_path / "o"
    assert cli.main(["build", "demo", str(out)], lab_dir=tmp_path) == 0
    assert (out / "f").read_text() == "x"


def test_build_invalid_name(tmp_path):
    assert cli.main(["build", "nope", str(tmp_path / "o")]) != 0


def test_script_invocation(tmp_path):
    script = str(ROOT / "lab" / "cli.py")
    r = subprocess.run([sys.executable, script, "list"], capture_output=True, text=True)
    assert r.returncode == 0 and "healthy" in r.stdout
    r = subprocess.run([sys.executable, script, "build", "nope", str(tmp_path / "x")])
    assert r.returncode != 0


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
