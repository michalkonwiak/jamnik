"""The user's own checkout: what changed, staging, commits, branches, and the remote.

Every function does one thing the user asked for on a screen that showed the state it acts on.
Calls that commit or push name that state (`staged`, `head`), and are refused when it moved, so
nothing is committed or published that the user did not see.

What is left out on purpose: force pushes, history rewriting, and merges with conflicts to
resolve. Git tools do those, and each can lose work. Discarding keeps what it takes away in a ref
of its own, so it can be put back.

JAMNIK's git calls skip the repository's hooks. A commit or push runs them only when the caller
asks, the repository is trusted, and no hook file has uncommitted changes.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Literal

from pydantic import Field

from jamnik import store, trust
from jamnik.ir import Kind, Model, TaskSpec
from jamnik.loop import Closed, RunState
from jamnik.providers import SECRET_TEXT, check_env, redact
from jamnik.repo import DIFF_SAFE, SECRET, git_argv

FILES_LIMIT = 2000
DIFF_LIMIT = 400_000
TIMEOUT_S = 30
NETWORK_TIMEOUT_S = 120
HOOK_TIMEOUT_S = 600
COMMIT_HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit")
PUSH_HOOKS = ("pre-push",)
RUN_BRANCH = re.compile(r"^jamnik/run-(\d+)$")
MARKER = re.compile(rb"^(<{7}|>{7})( |\r?$)", re.MULTILINE)
DISCARDED = "refs/jamnik/discarded"
DISCARDED_SHOWN = 20
PLAIN = ("--no-color", "--src-prefix=a/", "--dst-prefix=b/")

FileState = Literal["added", "modified", "deleted", "renamed", "typechange"]
STATES: dict[str, FileState] = {
    "A": "added",
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "C": "added",
    "T": "typechange",
}


class GitRefused(Exception):
    """Git or JAMNIK declined, and nothing changed. The message says why."""


class ChangedFile(Model):
    path: str
    old_path: str | None = Field(default=None, description="Before a rename")
    staged: FileState | None
    unstaged: FileState | None
    untracked: bool = False
    conflict: bool = False
    secret: bool = Field(default=False, description="Looks like a secret: not shown, not staged")


class PushTarget(Model):
    remote: str
    branch: str
    url: str = Field(description="Without credentials")
    exists: bool = Field(description="The branch was on the remote at the last fetch")
    commits: int = Field(description="Commits the push would add, as of the last fetch")


class Discarded(Model):
    """Unstaged changes the user threw away, kept until they are put back or the ref is deleted."""

    id: str
    at: float
    paths: list[str]


class GitStatus(Model):
    branch: str | None = Field(description="null: detached HEAD")
    head: str | None = Field(description="null: no commit yet")
    default_branch: str | None
    upstream: str | None
    ahead: int
    behind: int
    operation: str | None = Field(description="A merge, rebase, cherry-pick, or revert in progress")
    files: list[ChangedFile]
    truncated: bool
    staged: str = Field(description="Names the staged content; `git.commit` takes it back")
    push: PushTarget | None
    commit_hooks: list[str]
    push_hooks: list[str]
    has_identity: bool = Field(description="git knows who the author is")
    discarded: list[Discarded] = Field(
        description="Changes discarded in JAMNIK that can be put back, latest first"
    )


class FileDiff(Model):
    text: str
    truncated: bool
    hunks: int = Field(description="Hunks that can be staged one by one; 0: only the whole file")
    digest: str = Field(description="Names this diff; `git.stage_hunks` takes it back")


class Commit(Model):
    sha: str
    subject: str
    author: str
    at: float
    refs: list[str]
    on_remote: bool | None = Field(description="null: the repository has no remote")


class CommitDetail(Model):
    commit: Commit
    body: str
    text: str
    truncated: bool


class Branch(Model):
    name: str
    remote: str | None = Field(description="Set when only this remote has the branch")
    current: bool
    upstream: str | None
    ahead: int
    behind: int
    at: float
    subject: str
    worktree: str | None = Field(description="Another checkout that has it open")


class Worktree(Model):
    path: str
    branch: str | None
    run_id: int | None = Field(description="The JAMNIK run it belongs to")
    main: bool


class MessageProposal(Model):
    message: str
    source: str = Field(description="What it is based on")


def _env(network: bool = False) -> dict[str, str]:
    # Without a terminal, a prompt for a password would hang the call, so git and ssh must fail.
    extra = {"GIT_LITERAL_PATHSPECS": "1", "GIT_TERMINAL_PROMPT": "0"}
    if network and not os.environ.get("SSH_ASKPASS"):
        extra["SSH_ASKPASS_REQUIRE"] = "never"
    return check_env() | extra


def toplevel(path: Path) -> Path:
    top = _ask(path, "rev-parse", "--show-toplevel")
    if top is None:
        raise GitRefused(f"{path} is not a git repository")
    return Path(top).resolve()


def _run(
    root: Path,
    *args: str,
    stdin: bytes | None = None,
    hooks: bool = False,
    timeout: int = TIMEOUT_S,
    network: bool = False,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    argv = git_argv(*args)
    if hooks:
        at = argv.index("core.hooksPath=/dev/null")
        del argv[at - 1 : at + 1]
    try:
        return subprocess.run(
            argv,
            cwd=root,
            env=_env(network) | (env or {}),
            input=stdin if stdin is not None else b"",
            capture_output=True,
            timeout=timeout,
            check=False,
            start_new_session=network,
        )
    except subprocess.TimeoutExpired as e:
        raise GitRefused(f"git {args[0]} did not finish in {timeout} s and was stopped") from e


def _text(data: bytes) -> str:
    return data.decode("utf-8", "replace")


def _said(out: subprocess.CompletedProcess[bytes]) -> str:
    text = _text(out.stderr).strip() or _text(out.stdout).strip()
    return redact(re.sub(r"(?m)^(hint|warning): .*\n?", "", text).strip()[-2000:])


def _git(
    root: Path, *args: str, stdin: bytes | None = None, env: dict[str, str] | None = None
) -> bytes:
    out = _run(root, *args, stdin=stdin, env=env)
    if out.returncode:
        raise GitRefused(_said(out) or f"git {args[0]} failed")
    return out.stdout


def _ask(root: Path, *args: str) -> str | None:
    """One line from git, or None when it has no answer."""
    out = _run(root, *args)
    return _text(out.stdout).strip() or None if out.returncode == 0 else None


# Status ----------------------------------------------------------------------------------


def _files(entries: list[str]) -> list[ChangedFile]:
    found: list[ChangedFile] = []
    rest = iter(entries)
    for entry in rest:
        kind = entry[:1]
        if kind == "1":
            xy, path, old = entry[2:4], entry.split(" ", 8)[8], None
        elif kind == "2":
            xy, path, old = entry[2:4], entry.split(" ", 9)[9], next(rest)
        elif kind == "u":
            path = entry.split(" ", 10)[10]
            found.append(ChangedFile(path=path, staged=None, unstaged="modified", conflict=True))
            continue
        elif kind == "?":
            path = entry[2:]
            secret = bool(SECRET.search(path))
            found.append(
                ChangedFile(path=path, staged=None, unstaged="added", untracked=True, secret=secret)
            )
            continue
        else:
            continue
        found.append(
            ChangedFile(
                path=path,
                old_path=old,
                staged=STATES.get(xy[0]),
                unstaged=STATES.get(xy[1]),
                secret=bool(SECRET.search(path)),
            )
        )
    return found


def _operation(root: Path) -> str | None:
    marks = {
        "MERGE_HEAD": "merge",
        "rebase-merge": "rebase",
        "rebase-apply": "rebase",
        "CHERRY_PICK_HEAD": "cherry-pick",
        "REVERT_HEAD": "revert",
    }
    for mark, name in marks.items():
        path = _ask(root, "rev-parse", "--git-path", mark)
        if path and (root / path).exists():
            return name
    return None


def _hooks_dir(root: Path) -> Path | None:
    # The configured directory, so this one call must not carry JAMNIK's own override.
    out = _run(root, "rev-parse", "--git-path", "hooks", hooks=True)
    return root / _text(out.stdout).strip() if out.returncode == 0 else None


def _active(folder: Path | None, names: tuple[str, ...]) -> list[str]:
    return [n for n in names if folder and os.access(folder / n, os.X_OK)]


def _staged_digest(root: Path) -> str:
    raw = _git(root, "diff", "--cached", "--raw", "--no-abbrev", "--no-renames", "-z")
    return hashlib.sha256(raw).hexdigest()


def default_branch(root: Path) -> str | None:
    head = _ask(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head.removeprefix("origin/")
    for name in ("main", "master"):
        for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
            if _ask(root, "rev-parse", "--verify", "--quiet", ref):
                return name
    return None


def remotes(root: Path) -> list[str]:
    return _text(_git(root, "remote")).split()


def remote_url(root: Path, remote: str) -> str:
    url = _ask(root, "remote", "get-url", "--push", remote) or ""
    return re.sub(r"//[^/@]+@", "//", url)


def _push_target(root: Path, branch: str | None, head: str | None) -> PushTarget | None:
    known = remotes(root)
    if not branch or not head or not known:
        return None
    tracked = _ask(root, "config", f"branch.{branch}.remote")
    remote = (
        _ask(root, "config", f"branch.{branch}.pushRemote")
        or _ask(root, "config", "remote.pushDefault")
        or tracked
    )
    if remote not in known:
        remote = "origin" if "origin" in known else known[0]
    merges = _ask(root, "config", f"branch.{branch}.merge")
    name = merges.removeprefix("refs/heads/") if merges and remote == tracked else branch
    ref = f"refs/remotes/{remote}/{name}"
    exists = bool(_ask(root, "rev-parse", "--verify", "--quiet", ref))
    new = [f"{ref}..{head}"] if exists else [head, "--not", f"--remotes={remote}"]
    count = _ask(root, "rev-list", "--count", *new)
    return PushTarget(
        remote=remote,
        branch=name,
        url=remote_url(root, remote),
        exists=exists,
        commits=int(count or 0),
    )


def status(root: Path) -> GitStatus:
    out = _git(root, "status", "--porcelain=v2", "-z", "--branch", "--untracked-files=all")
    entries = _text(out).split("\0")
    info = dict(e[2:].split(" ", 1) for e in entries if e.startswith("# "))
    files = _files([e for e in entries if not e.startswith("# ")])
    head = None if info.get("branch.oid") == "(initial)" else info.get("branch.oid")
    branch = info.get("branch.head")
    branch = None if branch == "(detached)" else branch
    ahead, behind = (abs(int(n)) for n in info.get("branch.ab", "+0 -0").split())
    folder = _hooks_dir(root)
    return GitStatus(
        branch=branch,
        head=head,
        default_branch=default_branch(root),
        upstream=info.get("branch.upstream"),
        ahead=ahead,
        behind=behind,
        operation=_operation(root),
        files=sorted(files[:FILES_LIMIT], key=lambda f: f.path),
        truncated=len(files) > FILES_LIMIT,
        staged=_staged_digest(root),
        push=_push_target(root, branch, head),
        commit_hooks=_active(folder, COMMIT_HOOKS),
        push_hooks=_active(folder, PUSH_HOOKS),
        has_identity=_ask(root, "var", "GIT_AUTHOR_IDENT") is not None,
        discarded=_discarded(root),
    )


# Diffs and staging -----------------------------------------------------------------------


def _find(root: Path, paths: list[str]) -> list[ChangedFile]:
    """The changed files at `paths`. Only paths git reports as changed are ever passed on."""
    files = {f.path: f for f in status(root).files}
    missing = [p for p in paths if p not in files]
    if missing:
        raise GitRefused(f"{missing[0]} has no changes any more")
    return [files[p] for p in paths]


def _raw_diff(root: Path, f: ChangedFile, staged: bool) -> bytes:
    if f.untracked:
        # Exits 1 because the files differ, as they always do.
        return _run(root, "diff", *PLAIN, "--no-index", "--", "/dev/null", f.path).stdout
    names = [f.path, *([f.old_path] if f.old_path else [])]
    side = ["--cached", "-M"] if staged else []
    return _git(root, "diff", *PLAIN, *side, "--", *names)


def _split(diff: bytes) -> tuple[bytes, list[bytes]]:
    """The file header and the hunks. Content lines start with a space, +, -, or a backslash,
    so a line that starts with @@ is always a hunk's."""
    head, *hunks = re.split(rb"(?m)^(?=@@ )", diff)
    return head, hunks


def diff(root: Path, path: str, staged: bool) -> FileDiff:
    f = _find(root, [path])[0]
    if f.secret:
        raise GitRefused(f"{path} looks like a file with secrets, so JAMNIK does not show it")
    raw = _raw_diff(root, f, staged)
    text = _text(raw)
    whole_only = f.untracked or f.conflict or (f.staged in ("added", "renamed") and staged)
    return FileDiff(
        text=text[:DIFF_LIMIT],
        truncated=len(text) > DIFF_LIMIT,
        hunks=0 if whole_only else len(_split(raw)[1]),
        digest=hashlib.sha256(raw).hexdigest(),
    )


def stage(root: Path, paths: list[str]) -> None:
    files = _find(root, paths)
    for f in files:
        if f.secret:
            raise GitRefused(
                f"{f.path} looks like a file with secrets. JAMNIK does not stage it; use git if you mean to."
            )
        if f.conflict:
            at = root / f.path
            if at.is_file() and MARKER.search(at.read_bytes()):
                raise GitRefused(f"{f.path} still has conflict markers")
    _git(root, "add", "-A", "--", *paths)


def unstage(root: Path, paths: list[str]) -> None:
    names = [n for f in _find(root, paths) for n in (f.path, f.old_path) if n]
    if _ask(root, "rev-parse", "--verify", "--quiet", "HEAD"):
        _git(root, "reset", "-q", "--", *names)
    else:
        _git(root, "rm", "-q", "--cached", "--", *names)


def discard(root: Path, paths: list[str]) -> None:
    """Make files what the index says they are, and keep what they were (`put_back`). Staged
    changes stay staged. A file that is not in git is removed."""
    files = _find(root, paths)
    for f in files:
        if f.secret:
            raise GitRefused(f"{f.path} looks like a file with secrets; use git to discard it")
        if f.conflict:
            raise GitRefused(f"{f.path} has a conflict to resolve first")
        if f.unstaged is None:
            raise GitRefused(f"{f.path} has no unstaged changes")
        if (root / f.path).is_dir() and not (root / f.path).is_symlink():
            raise GitRefused(f"{f.path} is a repository of its own; use git inside it")
    names = [n for f in files for n in (f.path, f.old_path) if n]
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(
            _text(_git(root, "rev-parse", "--path-format=absolute", "--git-path", "index")).strip()
        )
        at = Path(tmp) / "index"
        if index.exists():
            shutil.copy2(index, at)
        aside = {"GIT_INDEX_FILE": str(at)}
        before = _keep(root, aside, "Before", None)
        _git(root, "add", "-A", "-f", "--", *names, env=aside)
        kept = _keep(root, aside, "Discarded in JAMNIK", before)
        # An editor may have saved in between. What it wrote is not in the copy, so it stays.
        if _run(root, "diff-files", "--quiet", "--", *names, env=aside).returncode:
            raise GitRefused("a file changed while it was being discarded; nothing was discarded")
        _git(root, "update-ref", f"{DISCARDED}/{time.time_ns()}", kept)
    if tracked := [f.path for f in files if not f.untracked]:
        _git(root, "restore", "--worktree", "--", *tracked)
    for f in files:
        if f.untracked:
            (root / f.path).unlink(missing_ok=True)


def _keep(root: Path, index: dict[str, str], message: str, parent: str | None) -> str:
    who = {f"GIT_{x}_{y}": v for x in ("AUTHOR", "COMMITTER") for y, v in _JAMNIK.items()}
    tree = _text(_git(root, "write-tree", env=index)).strip()
    above = ["-p", parent] if parent else []
    made = _git(root, "commit-tree", "--no-gpg-sign", tree, *above, "-m", message, env=who)
    return _text(made).strip()


_JAMNIK = {"NAME": "JAMNIK", "EMAIL": "jamnik@localhost"}


def _paths_in(root: Path, ref: str) -> list[str]:
    out = _git(root, "diff-tree", "-r", "-z", "--no-renames", "--name-only", f"{ref}^", ref)
    return [p for p in _text(out).split("\0") if p]


def _discarded(root: Path) -> list[Discarded]:
    out = _git(
        root,
        *("for-each-ref", "--sort=-refname", f"--count={DISCARDED_SHOWN}"),
        *("--format=%(refname) %(committerdate:unix)", DISCARDED),
    )
    found: list[Discarded] = []
    for line in _text(out).splitlines():
        ref, at = line.split(" ")
        found.append(Discarded(id=ref.rsplit("/", 1)[1], at=float(at), paths=_paths_in(root, ref)))
    return found


def put_back(root: Path, which: str) -> None:
    """Write discarded changes into their files again, unless a file has new changes."""
    ref = f"{DISCARDED}/{which}"
    if not which.isdecimal() or not _ask(root, "rev-parse", "--verify", "--quiet", ref):
        raise GitRefused("these changes are not kept any more")
    paths = _paths_in(root, ref)
    busy = {f.path for f in status(root).files if f.unstaged or f.conflict} & set(paths)
    ignored = {
        p
        for p in paths
        if os.path.lexists(root / p) and not _ask(root, "ls-files", "--error-unmatch", "--", p)
    }
    if there := sorted(busy | ignored):
        raise GitRefused(f"{there[0]} has changes of its own; commit or discard them first")
    if since := [p for p in paths if _index_blob(root, p) != _blob(root, f"{ref}^", p)]:
        raise GitRefused(
            f"{since[0]} was changed in git since; `git show {ref}` has what was discarded"
        )
    gone = [p for p in paths if _blob(root, ref, p) is None]
    if back := [p for p in paths if p not in gone]:
        _git(root, "restore", f"--source={ref}", "--worktree", "--", *back)
    for p in gone:
        (root / p).unlink(missing_ok=True)
    _git(root, "update-ref", "-d", ref)


def _blob(root: Path, ref: str, path: str) -> str | None:
    said = _ask(root, "ls-tree", "-z", ref, "--", path)
    return said.split("\t")[0] if said else None


def _index_blob(root: Path, path: str) -> str | None:
    said = _ask(root, "ls-files", "-s", "-z", "--", path)
    if not said:
        return None
    mode, blob, _ = said.split("\t")[0].split(" ")
    return f"{mode} blob {blob}"


def stage_hunks(root: Path, path: str, hunks: list[int], digest: str, staged: bool) -> None:
    """Stage some hunks of a file, or with `staged` take them out again."""
    f = _find(root, [path])[0]
    if f.secret:
        raise GitRefused(f"{path} looks like a file with secrets")
    raw = _raw_diff(root, f, staged)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise GitRefused(f"{path} changed since this diff was shown; read it again")
    header, found = _split(raw)
    if not hunks or not all(0 <= n < len(found) for n in hunks):
        raise GitRefused("no such hunk")
    patch = header + b"".join(found[n] for n in sorted(set(hunks)))
    _git(
        root,
        *("apply", "--cached", "--whitespace=nowarn", *(["-R"] if staged else []), "-"),
        stdin=patch,
    )


# Commits ---------------------------------------------------------------------------------


def _allow_hooks(root: Path, names: tuple[str, ...]) -> None:
    """Hooks are repository code outside the check sandbox: they need trust, and an agent's
    change to one must be committed by the user before it can run."""
    folder = _hooks_dir(root)
    if not _active(folder, names) or folder is None:
        return
    try:
        trust.require(root)
    except trust.Untrusted as e:
        raise GitRefused(str(e)) from e
    if not folder.resolve().is_relative_to(root.resolve()):
        return
    inside = folder.resolve().relative_to(root.resolve())
    if inside.parts and inside.parts[0] != ".git":
        top = inside.parts[0]
        for f in status(root).files:
            if Path(f.path).parts[0] == top:
                raise GitRefused(
                    f"{f.path} belongs to the git hooks and has uncommitted changes. "
                    "Read it, then commit it without hooks first."
                )


def commit(root: Path, message: str, staged: str, hooks: bool) -> Commit:
    if not message.strip():
        raise GitRefused("the commit needs a message")
    now = status(root)
    if any(f.conflict for f in now.files):
        raise GitRefused("resolve the conflicts first")
    if not any(f.staged for f in now.files) and now.operation != "merge":
        raise GitRefused("nothing is staged")
    if now.staged != staged:
        raise GitRefused("the staged changes are not the ones shown any more; read them again")
    secret = next(
        (f.path for f in now.files if f.staged and f.staged != "deleted" and f.secret), None
    )
    if secret:
        raise GitRefused(f"{secret} looks like a file with secrets; unstage it")
    added = _text(_git(root, "diff", "--cached", "-U0", *PLAIN))
    lines = "\n".join(x for x in added.splitlines() if x.startswith("+"))
    if SECRET_TEXT.search(lines):
        raise GitRefused(
            "the staged change contains what looks like a token or a private key. "
            "If it is a false alarm, commit with git in a terminal."
        )
    if hooks:
        _allow_hooks(root, COMMIT_HOOKS)
    out = _run(
        root,
        *("commit", "-q", "-F", "-"),
        stdin=message.strip().encode() + b"\n",
        hooks=hooks,
        timeout=HOOK_TIMEOUT_S if hooks else NETWORK_TIMEOUT_S,
    )
    if out.returncode:
        raise GitRefused(_said(out) or "git commit failed")
    return log(root, 1)[0]


CONVENTIONAL = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\(.+?\))?!?: "
)
PREFIX = {
    Kind.FEATURE: "feat",
    Kind.BUGFIX: "fix",
    Kind.REFACTOR: "refactor",
    Kind.PERFORMANCE: "perf",
    Kind.TEST: "test",
    Kind.DOCS: "docs",
}


def propose_message(root: Path) -> MessageProposal:
    """A first draft from local facts, without a model: the request behind the taken run whose
    files are staged, or else the staged files."""
    files = [f for f in status(root).files if f.staged]
    if not files:
        raise GitRefused("nothing is staged")
    paths = {f.path for f in files}
    recent = [c.subject for c in log(root, 20)]
    conventional = sum(bool(CONVENTIONAL.match(s)) for s in recent) * 2 > len(recent)
    for raw in store.runs(root, 20):
        run = RunState.model_validate_json(raw)
        if run.closed is not Closed.TAKEN or not run.bundle:
            continue
        if not paths <= set(run.bundle.changed_files):
            continue
        compiled = store.entry(root, run.compile_id)
        if compiled is None:
            continue
        return MessageProposal(
            message=_subject(compiled.spec, conventional), source=f"run #{run.id}"
        )
    states = {f.staged for f in files}
    verb = "Add" if states == {"added"} else "Remove" if states == {"deleted"} else "Update"
    names = sorted({Path(p).name for p in paths})
    what = " and ".join(names) if len(names) < 3 else f"{len(names)} files"
    message = f"chore: {verb.lower()} {what}" if conventional else f"{verb} {what}"
    return MessageProposal(message=message, source="the staged files")


def _subject(spec: TaskSpec, conventional: bool) -> str:
    intent = " ".join(spec.intent.split()).rstrip(".")
    first = re.split(r"(?<=[.!?])\s", intent)[0].rstrip(".")
    subject = first if len(first) <= 72 else first[:72].rsplit(" ", 1)[0]
    if conventional:
        subject = f"{PREFIX.get(spec.kind, 'chore')}: {subject[:1].lower()}{subject[1:]}"
    return subject if subject.endswith(intent) or len(intent) <= 72 else f"{subject}\n\n{intent}."


LOG_FORMAT = "--format=%H%x1f%s%x1f%an%x1f%at%x1f%D%x1f%b%x1e"


def _commits(root: Path, *args: str) -> list[tuple[Commit, str]]:
    if not _ask(root, "rev-parse", "--verify", "--quiet", "HEAD"):
        return []
    local: set[str] | None = None
    if remotes(root):
        local = set(
            _text(_git(root, "rev-list", "--max-count=2000", "HEAD", "--not", "--remotes")).split()
        )
    found: list[tuple[Commit, str]] = []
    for entry in _text(_git(root, "log", LOG_FORMAT, *args)).split("\x1e"):
        if not entry.strip():
            continue
        sha, subject, author, at, refs, body = entry.strip("\n").split("\x1f")
        commit = Commit(
            sha=sha,
            subject=subject,
            author=author,
            at=float(at),
            refs=[r for r in refs.split(", ") if r],
            on_remote=None if local is None else sha not in local,
        )
        found.append((commit, body.strip()))
    return found


def log(root: Path, limit: int, skip: int = 0) -> list[Commit]:
    return [c for c, _ in _commits(root, f"--max-count={limit}", f"--skip={skip}")]


def between(root: Path, base: str, head: str, limit: int = 100) -> list[Commit]:
    """Commits on `head` that `base` does not have, newest first."""
    return [c for c, _ in _commits(root, f"--max-count={limit}", f"{base}..{head}")]


def show(root: Path, sha: str) -> CommitDetail:
    if (
        not re.fullmatch(r"[0-9a-f]{7,64}", sha)
        or not _ask(root, "cat-file", "-t", sha) == "commit"
    ):
        raise GitRefused("no such commit")
    commit, body = _commits(root, "--max-count=1", sha)[0]
    # A merge shows what it brought in: its difference to the first parent.
    changes = ("show", "--format=", "--first-parent", "-m", *DIFF_SAFE, *PLAIN)
    names = _text(_git(root, *changes, "--name-only", "-z", sha)).split("\0")
    keep = [n for n in names if n and not SECRET.search(n)]
    text = _text(_git(root, *changes, sha, "--", *keep)) if keep else ""
    return CommitDetail(
        commit=commit, body=body, text=text[:DIFF_LIMIT], truncated=len(text) > DIFF_LIMIT
    )


# Branches and worktrees ------------------------------------------------------------------


def branches(root: Path) -> list[Branch]:
    names = "refname HEAD upstream:short upstream:track,nobracket committerdate:unix worktreepath"
    form = "%00".join(f"%({n})" for n in [*names.split(), "contents:subject"])
    here = str(root.resolve())
    out: list[Branch] = []
    local: set[str] = set()
    rows = _text(_git(root, "for-each-ref", f"--format={form}", "refs/heads", "refs/remotes"))
    for row in rows.splitlines():
        ref, head, upstream, track, at, worktree, subject = row.split("\0")
        remote = None
        if ref.startswith("refs/heads/"):
            name = ref.removeprefix("refs/heads/")
            local.add(name)
            if RUN_BRANCH.match(name):
                continue
        else:
            remote, _, name = ref.removeprefix("refs/remotes/").partition("/")
            if name == "HEAD" or name in local:
                continue
        moved = dict(part.split(" ") for part in track.split(", ") if " " in part)
        out.append(
            Branch(
                name=name,
                remote=remote,
                current=head == "*",
                upstream=upstream or None,
                ahead=int(moved.get("ahead", 0)),
                behind=int(moved.get("behind", 0)),
                at=float(at or 0),
                subject=subject,
                worktree=worktree if worktree and worktree != here else None,
            )
        )
    return sorted(out, key=lambda b: (not b.current, b.remote is not None, -b.at))


def switch(root: Path, name: str, create: bool) -> None:
    """Move to a branch. Uncommitted changes come along; git refuses when they would be lost."""
    if create:
        if _run(root, "check-ref-format", "--branch", name).returncode or name.startswith("-"):
            raise GitRefused(f"{name!r} is not a valid branch name")
        _git(root, "switch", "-q", "--no-track", "-c", name)
        return
    known = next((b for b in branches(root) if b.name == name), None)
    if not known:
        raise GitRefused(f"no branch {name}")
    if known.remote:
        _git(root, "switch", "-q", "-c", name, "--track", f"{known.remote}/{name}")
    else:
        _git(root, "switch", "-q", name)


def worktrees(root: Path) -> list[Worktree]:
    out: list[Worktree] = []
    for block in _text(_git(root, "worktree", "list", "--porcelain", "-z")).split("\0\0"):
        fields: dict[str, str] = {}
        for line in block.split("\0"):
            key, _, value = line.partition(" ")
            fields[key] = value
        if "worktree" not in fields:
            continue
        branch = fields.get("branch", "").removeprefix("refs/heads/") or None
        run = RUN_BRANCH.match(branch or "")
        out.append(
            Worktree(
                path=fields["worktree"],
                branch=branch,
                run_id=int(run.group(1)) if run else None,
                main=not out,
            )
        )
    return out


# The remote ------------------------------------------------------------------------------


def fetch_remote(root: Path) -> None:
    out = _run(root, "fetch", "-q", "--all", timeout=NETWORK_TIMEOUT_S, network=True)
    if out.returncode:
        raise GitRefused(_said(out) or "git fetch failed")


def pull(root: Path) -> int:
    """Fetch, then move the branch forward. Returns how many commits arrived. A branch that
    diverged is left alone: merging or rebasing it is the user's decision."""
    fetch_remote(root)
    now = status(root)
    if not now.upstream:
        raise GitRefused("this branch does not follow a remote branch")
    if now.behind and now.ahead:
        raise GitRefused(
            f"{now.branch} and {now.upstream} both have new commits "
            f"({now.ahead} here, {now.behind} there). Merge or rebase with git."
        )
    if now.behind:
        _git(root, "merge", "-q", "--ff-only", "@{upstream}")
    return now.behind


def push(root: Path, target: PushTarget, head: str, hooks: bool) -> None:
    """Publish exactly the commit the user confirmed, to exactly the branch shown. Never forced."""
    now = status(root)
    if now.head != head or not now.push:
        raise GitRefused("the branch moved since you confirmed the push; review it again")
    if (now.push.remote, now.push.branch, now.push.url) != (
        target.remote,
        target.branch,
        target.url,
    ):
        raise GitRefused("the push target changed since you confirmed it; review it again")
    if hooks:
        _allow_hooks(root, PUSH_HOOKS)
    out = _run(
        root,
        *("push", "--porcelain", target.remote, f"{head}:refs/heads/{target.branch}"),
        hooks=hooks,
        timeout=HOOK_TIMEOUT_S if hooks else NETWORK_TIMEOUT_S,
        network=True,
    )
    if out.returncode:
        if re.search(rb"(?m)^!.*\[rejected\]", out.stdout):
            raise GitRefused(
                f"{target.remote}/{target.branch} has commits you do not have. Pull first."
            )
        raise GitRefused(_said(out) or "git push failed")
    if not now.upstream:
        _git(root, "branch", "-q", f"--set-upstream-to={target.remote}/{target.branch}")
