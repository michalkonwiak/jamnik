"""Open a file of a repository in the user's own editor.

JAMNIK shows code and never edits it by hand; that is what the user's editor is for. Nothing is
guessed about how an editor is set up: an editor is listed when its command, or its app on macOS,
is there.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from jamnik.ir import Model

APPS = (Path("/Applications"), Path.home() / "Applications")
START_S = 8
# macOS opens a text file in the app the user chose for text. It never runs the file.
SYSTEM = "system"


class EditorRefused(Exception):
    pass


class Editor(Model):
    id: str
    name: str


def _goto(root: Path, path: Path, line: int) -> list[str]:
    return [str(root), "--goto", f"{path}:{line}"]


def _colon(root: Path, path: Path, line: int) -> list[str]:
    return [str(root), f"{path}:{line}"]


def _flag(root: Path, path: Path, line: int) -> list[str]:
    return ["--line", str(line), str(path)]


# id, name, commands inside the app bundle, how it takes a line.
_JETBRAINS = (
    ("idea", "IntelliJ IDEA"),
    ("pycharm", "PyCharm"),
    ("webstorm", "WebStorm"),
    ("goland", "GoLand"),
    ("rustrover", "RustRover"),
)
_KNOWN: tuple[tuple[str, str, str, Callable[[Path, Path, int], list[str]]], ...] = (
    ("code", "Visual Studio Code", "Contents/Resources/app/bin/code", _goto),
    ("cursor", "Cursor", "Contents/Resources/app/bin/cursor", _goto),
    ("windsurf", "Windsurf", "Contents/Resources/app/bin/windsurf", _goto),
    ("zed", "Zed", "Contents/MacOS/cli", _colon),
    ("subl", "Sublime Text", "Contents/SharedSupport/bin/subl", _colon),
    *((name, title, f"Contents/MacOS/{name}", _flag) for name, title in _JETBRAINS),
)


def _command(name: str, title: str, inside: str) -> str | None:
    if found := shutil.which(name):
        return found
    if sys.platform == "darwin":
        for folder in APPS:
            if (at := folder / f"{title}.app" / inside).is_file():
                return str(at)
    return None


def installed() -> list[Editor]:
    found = [Editor(id=i, name=n) for i, n, inside, _ in _KNOWN if _command(i, n, inside)]
    if sys.platform == "darwin":
        found.append(Editor(id=SYSTEM, name="The app macOS uses for text"))
    return found


def _argv(chosen: str | None, root: Path, path: Path, line: int) -> list[str]:
    have = installed()
    if not have:
        raise EditorRefused("JAMNIK found no editor it knows; copy the path instead")
    pick = chosen or have[0].id
    if pick not in {e.id for e in have}:
        raise EditorRefused(f"the editor {pick} is not installed any more; choose one in Settings")
    if pick == SYSTEM:
        return ["/usr/bin/open", "-t", str(path)]
    for name, title, inside, how in _KNOWN:
        if name == pick and (command := _command(name, title, inside)):
            return [command, *how(root, path, line)]
    raise EditorRefused(f"the editor {pick} could not be found")


def open_file(root: Path, rel: str, line: int = 1, chosen: str | None = None) -> None:
    """Open `rel` at `line`. Only a file inside `root` is opened, wherever a link in it leads."""
    root = root.resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise EditorRefused(f"{rel} is outside the repository")
    if not path.is_file():
        raise EditorRefused(f"{rel} is not in this copy of the code")
    argv = _argv(chosen, root, path, max(1, line))
    try:
        started = subprocess.Popen(
            argv,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as e:
        raise EditorRefused(f"could not start {argv[0]}: {e.strerror}") from e
    try:
        _, said = started.communicate(timeout=START_S)
    except subprocess.TimeoutExpired:
        return  # some editors keep their command running for as long as they are open
    if started.returncode:
        text = said.decode("utf-8", "replace").strip()[-300:]
        raise EditorRefused(text or f"{argv[0]} ended with exit code {started.returncode}")
