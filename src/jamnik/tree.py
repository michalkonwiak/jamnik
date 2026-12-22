"""Which version of the code a run works on, and how a copy of it is made. See ADR 0032.

The user's index, HEAD, branches, and files are never touched. A copy of uncommitted work is a git
commit object nobody's branch points to, built in a throwaway index; a run's worktree starts there.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path

from pydantic import Field

from jamnik.ir import Model
from jamnik.repo import Repo, git_argv

# A file git does not know yet, above this size, is data or a build product more often than work.
UNTRACKED_LIMIT = 5_000_000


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
        description="Uncommitted files that are not, because of their name, place, or size",
    )


class NoSuchCommit(ValueError):
    pass


def git(cwd: str | Path, *args: str, index: Path | None = None) -> str:
    env = {**os.environ, "GIT_INDEX_FILE": str(index)} if index else None
    out = subprocess.run(
        git_argv(*args), cwd=cwd, capture_output=True, text=True, check=True, env=env
    )
    return out.stdout.strip()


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
            names = (f"--pathspec-from-file={listed}", "--pathspec-file-nul")
            git(root, "--literal-pathspecs", "add", "-A", *names, index=index)
        return git(root, "write-tree", index=index)


def uncommitted(repo: Repo) -> tuple[list[str], list[str]]:
    """Uncommitted files a copy takes along, and the ones it leaves out."""
    kept = set(repo.dirty())
    changed = repo.changed()
    if kept:
        out = git(repo.root, "ls-files", "-z", "--others", "--exclude-standard")
        for path in out.split("\0"):
            if path in kept and _size(repo.root / path) > UNTRACKED_LIMIT:
                kept.discard(path)
    return [p for p in changed if p in kept], [p for p in changed if p not in kept]


def _size(path: Path) -> int:
    try:
        return path.lstat().st_size
    except OSError:
        return 0


def current(repo: Repo) -> Tree:
    """The checkout as it is."""
    if not repo.is_git:
        return Tree(kind=TreeKind.LIVE, commit=None)
    try:
        commit = resolve(repo.root, "HEAD")
    except NoSuchCommit:  # before the first commit
        commit = None
    return Tree(kind=TreeKind.LIVE, commit=commit, changed=repo.changed())


def copied(repo: Repo, ref: str | None) -> tuple[Tree, str]:
    """What a worktree should start from, and the commit that holds it: `ref`, or without one the
    checkout as it is, uncommitted work included."""
    if ref is not None:
        commit = resolve(repo.root, ref)
        return Tree(kind=TreeKind.COMMIT, commit=commit, ref=ref), commit
    head = resolve(repo.root, "HEAD")
    kept, left_out = uncommitted(repo)
    if not kept:
        return Tree(kind=TreeKind.COMMIT, commit=head, left_out=left_out), head
    # The author is JAMNIK on purpose: this commit is a technical copy, not the user's.
    who = ("-c", "user.name=JAMNIK", "-c", "user.email=jamnik@localhost", "-c", "commit.gpgSign=no")
    message = "Uncommitted work, copied by JAMNIK for a run"
    copy = git(repo.root, *who, "commit-tree", write(repo.root, kept), "-p", head, "-m", message)
    return Tree(kind=TreeKind.SNAPSHOT, commit=head, changed=kept, left_out=left_out), copy


@contextmanager
def checked_out(root: Path, commit: str) -> Generator[Path]:
    """A temporary checkout of a commit, to read it."""
    with tempfile.TemporaryDirectory(prefix="jamnik-tree-") as tmp:
        path = Path(tmp).resolve() / root.name
        git(root, "worktree", "add", "-q", "--detach", str(path), commit)
        try:
            yield path
        finally:
            git(root, "worktree", "remove", "--force", str(path))
