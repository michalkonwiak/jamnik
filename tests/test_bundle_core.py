import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

from jamnik import doctor

spec = importlib.util.spec_from_file_location(
    "bundle_core", Path(__file__).parent.parent / "scripts" / "bundle_core.py"
)
assert spec
assert spec.loader
bundle_core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle_core)


def _bundle(root: Path) -> Path:
    """A stand-in for build/core/python/bin: a `python3` that prints how it was called, and the
    console scripts uv leaves behind with this machine's path in their shebang."""
    bin_dir = root / "App.app/Contents/Resources/core/python/bin"
    bin_dir.mkdir(parents=True)
    python = bin_dir / "python3"
    python.write_text('#!/bin/sh\necho "$0 $*"\n')
    python.chmod(0o755)
    for script in ("jamnik", "typer", "pydoc3"):
        (bin_dir / script).write_text(f"#!{root}/build/python3\n")
    bundle_core.write_launcher(bin_dir)
    return bin_dir


def test_the_launcher_runs_the_bundled_core_after_the_app_moves_and_through_a_symlink(
    tmp_path: Path,
) -> None:
    bin_dir = _bundle(tmp_path / "build")
    assert sorted(p.name for p in bin_dir.iterdir()) == ["jamnik", "python3"]
    moved = tmp_path / "Applications"
    (tmp_path / "build").rename(moved)
    link = tmp_path / "local-bin" / "jamnik"
    link.parent.mkdir()
    link.symlink_to(moved / "App.app/Contents/Resources/core/python/bin/jamnik")

    out = subprocess.run(
        [link, "doctor", "-C", "my repo"], check=False, capture_output=True, text=True
    )

    assert out.returncode == 0, out.stderr
    python, args = out.stdout.strip().split(" ", 1)
    assert (
        Path(python).resolve()
        == (moved / "App.app/Contents/Resources/core/python/bin/python3").resolve()
    )
    assert args == "-I -m jamnik doctor -C my repo"


def test_doctor_says_how_to_put_the_bundled_command_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _bundle(tmp_path)
    monkeypatch.setattr("sys.executable", str(bin_dir / "python3"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    missing = doctor._command_finding()  # pyright: ignore[reportPrivateUsage]

    assert missing
    assert missing.level is doctor.Level.WARN
    assert f"ln -sf {bin_dir / 'jamnik'} ~/.local/bin/jamnik" in missing.fix

    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{tmp_path / 'empty'}")
    found = doctor._command_finding()  # pyright: ignore[reportPrivateUsage]

    assert found
    assert found.level is doctor.Level.OK
