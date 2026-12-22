"""Which version of the code a run works on, and how a copy of it is made. See ADR 0032.

The user's index, HEAD, branches, and files are never touched. A copy of uncommitted work is a git
commit object nobody's branch points to, built in a throwaway index; a run's worktree starts there.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path

from pydantic import Field

from jamnik.ir import Model
from jamnik.repo import SKIP_DIRS, Repo, git_argv, scan

# A file git does not know yet, above this size, is data or a build product more often than work.
UNTRACKED_LIMIT = 5_000_000
LOCKFILES = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb")
# How git marks a path both sides of a merge changed.
CONFLICT = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}


class TreeKind(StrEnum):
    LIVE = "live"  # the checkout itself, read as it is
    SNAPSHOT = "snapshot"  # a copy of the last commit plus the uncommitted work
    COMMIT = "commit"  # a copy of one commit, without uncommitted work


class Tree(Model):
    """The code a run worked on, recorded when it started."""

    kind: TreeKind
    commit: str | None = Field(description="The commit it is, or is based on; null: no git")
    ref: str | None = Field(default=None, description="The branch or commit as the user named it")
    changed: list[str] = Field(
        default_factory=list[str], description="Uncommitted files that are part of it"
    )
    left_out: list[str] = Field(
        default_factory=list[str],
        description="Uncommitted files that are not, because of their name, place, or size, and "
        "the submodules",
    )
    packages: list[str] = Field(
        default_factory=list[str],
        description="Installed packages copied along, so that the repository's checks can run",
    )
    ignored: list[str] = Field(
        default_factory=list[str],
        description="Files git ignores, so a copy has none of them; installed packages and build "
        "output are not listed",
    )


class NoSuchCommit(ValueError):
    pass


class Conflicted(ValueError):
    """The checkout holds a merge that is not finished, so its files are not code yet."""


# What git ignores in nearly every repository, and nobody expects a copy to have.
NOISE = re.compile(r"(^|/)(\.DS_Store|\.coverage|[^/]+\.(pyc|egg-info|tsbuildinfo|log))/?$")


def git(cwd: str | Path, *args: str, index: Path | None = None) -> str:
    """What git prints, as text to read: a file that is not UTF-8 shows replacement characters.
    Use `raw` for anything that goes back into a file."""
    env = {**os.environ, "GIT_INDEX_FILE": str(index)} if index else None
    out = subprocess.run(
        git_argv(*args),
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
        env=env,
        encoding="utf-8",
        errors="replace",
    )
    return out.stdout.strip()


def raw(cwd: str | Path, *args: str) -> bytes:
    return subprocess.run(git_argv(*args), cwd=cwd, capture_output=True, check=True).stdout


def names(cwd: str | Path, *args: str) -> list[str]:
    """The paths a git command lists, for one that takes `-z`: without it git quotes a name with
    a letter outside ASCII, and the quoted name is no file."""
    return [os.fsdecode(name) for name in raw(cwd, *args, "-z").split(b"\0") if name]


def resolve(root: Path, ref: str) -> str:
    """The commit a branch, tag, or commit name stands for."""
    try:
        # `--end-of-options`: a name can never be read as an option.
        return git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", ref + "^{commit}")
    except subprocess.CalledProcessError as e:
        raise NoSuchCommit(f"this repository has no branch or commit {ref!r}") from e


def write(root: str | Path, paths: Sequence[str]) -> str:
    """The git tree of HEAD with `paths` as they are on disk."""
    with tempfile.TemporaryDirectory(prefix="jamnik-index-") as tmp:
        index = Path(tmp) / "index"
        git(root, "read-tree", "HEAD", index=index)
        if paths:
            listed = Path(tmp) / "paths"
            listed.write_text("\0".join(paths))
            which = (f"--pathspec-from-file={listed}", "--pathspec-file-nul")
            git(root, "--literal-pathspecs", "add", "-A", *which, index=index)
        return git(root, "write-tree", index=index)


def uncommitted(repo: Repo) -> tuple[list[str], list[str]]:
    """Uncommitted files a copy takes along, and what it leaves out."""
    states = repo.status("--untracked-files=all")
    changed = [path for _, path in states]
    if open_ := [path for state, path in states if state in CONFLICT]:
        raise Conflicted(
            f"{', '.join(open_[:3])} {'has' if len(open_) == 1 else 'have'} an unresolved "
            "conflict; resolve it, or start from a commit"
        )
    kept = set(repo.dirty())
    if kept:
        out = git(repo.root, "ls-files", "-z", "--others", "--exclude-standard")
        for path in out.split("\0"):
            if path in kept and _size(repo.root / path) > UNTRACKED_LIMIT:
                kept.discard(path)
    modules = _submodules(repo.root)
    return [p for p in changed if p in kept and p not in modules], [
        *(p for p in changed if p not in kept and p not in modules),
        *(f"{m}/" for m in modules),
    ]


def _submodules(root: Path) -> list[str]:
    """Checked-out submodules. A worktree gets an empty directory for each."""
    if not (root / ".gitmodules").is_file():
        return []
    rows = names(root, "ls-files", "--stage")
    found = [row.split("\t", 1)[1] for row in rows if row.startswith("160000 ")]
    return [m for m in found if (root / m / ".git").exists()]


def packages(root: Path) -> list[str]:
    """The `node_modules` directories of the repository's own packages. They are copied because
    they hold no path to the checkout. A Python environment does: a project installed in it as
    editable is imported from the checkout, so checks in a copy would test the wrong code."""
    manifests = names(root, "ls-files", "--", "package.json", "**/package.json")
    found = (Path(m).parent / "node_modules" for m in manifests)
    return [str(p) for p in found if (root / p).is_dir() and not (root / p).is_symlink()]


def copy_packages(root: Path, copy: Path) -> list[str]:
    """Give a worktree the packages installed in the checkout, as a copy of its own that takes no
    space until it is written to. Only for the same lockfile, and only where the file system can
    do that: a full copy of thousands of files would cost more than the run's checks."""
    if any(_text(root / lock) != _text(copy / lock) for lock in LOCKFILES):
        return []
    return [p for p in packages(root) if not (copy / p).exists() and _clone(root / p, copy / p)]


def _text(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _clone(source: Path, target: Path) -> bool:
    if not target.parent.is_dir():
        return False
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None)
        return libc.clonefile(os.fsencode(source), os.fsencode(target), 0) == 0
    command = ["cp", "-a", "--reflink=always", "--", str(source), str(target)]
    if subprocess.run(command, capture_output=True, check=False).returncode == 0:
        return True
    shutil.rmtree(target, ignore_errors=True)
    return False


def _ignored(repo: Repo) -> list[str]:
    rows = repo.status("--ignored=traditional", "--untracked-files=normal")
    return [
        path
        for state, path in rows
        if state == "!!" and Path(path).name not in SKIP_DIRS and not NOISE.search(path)
    ]


def _size(path: Path) -> int:
    try:
        return path.lstat().st_size
    except OSError:
        return 0


def preview(repo: Repo, ref: str | None, edits: bool) -> Tree:
    """The code a run started now would work on. Writes nothing."""
    if ref is not None:
        return Tree(kind=TreeKind.COMMIT, commit=resolve(repo.root, ref), ref=ref)
    commit = None
    if repo.is_git:
        try:
            commit = resolve(repo.root, "HEAD")
        except NoSuchCommit:  # before the first commit
            if edits:
                raise
    if not edits:
        return Tree(kind=TreeKind.LIVE, commit=commit, changed=repo.changed())
    kept, left_out = uncommitted(repo)
    kind = TreeKind.SNAPSHOT if kept else TreeKind.COMMIT
    return Tree(kind=kind, commit=commit, changed=kept, left_out=left_out, ignored=_ignored(repo))


def held_by(repo: Repo, works_on: Tree) -> str:
    """The commit a worktree with this code starts from. For uncommitted work that is a new
    object no branch points to."""
    assert works_on.commit
    if works_on.kind is not TreeKind.SNAPSHOT:
        return works_on.commit
    # The author is JAMNIK on purpose: this commit is a technical copy, not the user's.
    who = ("-c", "user.name=JAMNIK", "-c", "user.email=jamnik@localhost", "-c", "commit.gpgSign=no")
    message = "Uncommitted work, copied by JAMNIK for a run"
    content = write(repo.root, works_on.changed)
    return git(repo.root, *who, "commit-tree", content, "-p", works_on.commit, "-m", message)


@contextmanager
def read(repo: Repo, ref: str | None) -> Generator[Repo]:
    """The repository to compile against: the checkout, or a temporary one of `ref`."""
    if ref is None:
        yield repo
        return
    commit = resolve(repo.root, ref)
    with tempfile.TemporaryDirectory(prefix="jamnik-tree-") as tmp:
        path = Path(tmp).resolve() / repo.root.name
        git(repo.root, "worktree", "add", "-q", "--detach", str(path), commit)
        try:
            yield scan(path)
        finally:
            git(repo.root, "worktree", "remove", "--force", str(path))
