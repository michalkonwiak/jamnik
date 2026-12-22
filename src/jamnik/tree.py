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
from jamnik.repo import Repo, git_argv, scan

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
    return Tree(kind=kind, commit=commit, changed=kept, left_out=left_out)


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
