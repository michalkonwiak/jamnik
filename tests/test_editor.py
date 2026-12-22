"""Opening a file in the user's editor. The editor is a script that writes down what it was given."""

import shutil
import sys
from pathlib import Path

import pytest

from jamnik import editor
from tests.protocol_client import Client


@pytest.fixture
def opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Only a fake `code` is installed; the file has the arguments of its last start."""
    found, log = tmp_path / "bin", tmp_path / "opened"
    found.mkdir()
    script = found / "code"
    script.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{log}"\n')
    script.chmod(0o755)
    monkeypatch.setattr(editor, "APPS", ())
    which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name: which(name, path=str(found)))
    return log


def test_a_file_opens_at_its_line_in_the_installed_editor(
    client: Client, shop_git: Path, opened: Path
) -> None:
    assert client.call("editor.list")[0] == {"id": "code", "name": "Visual Studio Code"}
    client.call("editor.open", repo=str(shop_git), path="src/shop/cart.py", line=4)
    root = shop_git.resolve()
    assert opened.read_text().splitlines() == [str(root), "--goto", f"{root}/src/shop/cart.py:4"]


def test_only_files_of_the_repository_open(
    client: Client, shop_git: Path, opened: Path, tmp_path: Path
) -> None:
    (tmp_path / "outside.txt").write_text("x")
    (shop_git / "way-out").symlink_to(tmp_path / "outside.txt")
    for path, why in (
        ("../outside.txt", "outside"),
        (str(tmp_path / "outside.txt"), "outside"),
        ("way-out", "outside"),
        ("shop/gone.py", "not in this copy"),
    ):
        error = client.reply("editor.open", repo=str(shop_git), path=path)["error"]
        assert why in error["message"]
    assert not opened.exists()


def test_an_editor_that_is_gone_or_fails_says_so(
    client: Client, shop_git: Path, opened: Path
) -> None:
    ask = {"repo": str(shop_git), "path": "src/shop/cart.py"}
    error = client.reply("editor.open", **ask, editor="zed")["error"]
    assert "not installed any more" in error["message"]
    (opened.parent / "bin/code").write_text("#!/bin/sh\necho no display >&2\nexit 3\n")
    assert "no display" in client.reply("editor.open", **ask)["error"]["message"]


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS always has an app for text")
def test_without_an_editor_the_message_says_what_to_do(
    client: Client, shop_git: Path, opened: Path
) -> None:
    (opened.parent / "bin/code").unlink()
    error = client.reply("editor.open", repo=str(shop_git), path="src/shop/cart.py")["error"]
    assert "copy the path" in error["message"]
