"""Run and grade the real-repository tasks (`tasks.json`, selected by `mine.py`). No model calls.

    uv run python -m evals.real.harness validate              # every task outside holdout
    uv run python -m evals.real.harness validate --split real-holdout

A task's working copy holds the upstream repository at the commit before the change, with the
history up to it and nothing after: the agent cannot find the solution in git. Its environment
is the change's pinned test dependencies in `.venv`, as `mine.py` judged it. A result is graded
with the upstream change's version of the test directory: the change's own tests decide whether
the task was solved, the whole suite whether anything else broke. Holdout tasks run only when
`--split` names their split, and nothing here changes a task.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Annotated, Any

import typer

from evals.real.mine import CACHE, HERE, REPOS, TIMEOUT_S, Repo, git

app = typer.Typer(add_completion=False)
DEPTH = 50  # history the agent sees, for `git log` context
TESTS = "tests"


def load() -> list[dict[str, Any]]:
    return json.loads((HERE / "tasks.json").read_text())


def select(split: str | None, ids: str | None = None) -> list[dict[str, Any]]:
    """Tasks in `split`; without one, every task outside holdout. Holdout runs only by name."""
    wanted = {i.strip() for i in ids.split(",")} if ids else None
    return [
        t
        for t in load()
        if (t["split"] == split or (split is None and not t["split"].endswith("holdout")))
        and (wanted is None or t["id"] in wanted)
    ]


def _repo(task: dict[str, Any]) -> Repo:
    return next(r for r in REPOS if r.name == task["repo"])


def _clone(repo: Repo) -> Path:
    source = CACHE / repo.name
    if not source.exists():
        CACHE.mkdir(exist_ok=True)
        (CACHE / ".gitignore").write_text("*\n")
        subprocess.run(["git", "clone", "-q", repo.url, str(source)], check=True)
    return source


def _run(args: list[str], cwd: Path) -> None:
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def prepare(task: dict[str, Any], dest: Path) -> Path:
    """The repository at the task's base commit in `dest`, with its pinned test environment in
    `dest/.venv` and the project installed into it."""
    repo = _repo(task)
    source = _clone(repo)
    dest.mkdir(parents=True)
    _run(["git", "init", "-q"], dest)
    _run(["git", "fetch", "-q", f"--depth={DEPTH}", str(source), task["base"]], dest)
    _run(["git", "checkout", "-q", "-b", "main", "FETCH_HEAD"], dest)
    _run(["git", "config", "user.email", "bench@example.invalid"], dest)
    _run(["git", "config", "user.name", "bench"], dest)
    with (dest / ".git/info/exclude").open("a") as f:
        f.write(".venv/\n")
    environment(task, dest)
    return dest


def environment(task: dict[str, Any], tree: Path) -> None:
    """The task's pinned test environment in `tree/.venv`, with the project installed from
    `tree`. A run's worktree needs its own, since `.venv` is not part of the checkout."""
    repo = _repo(task)
    pins = _pins(_clone(repo), task["fix"], repo)
    _run(["uv", "venv", "-q", "--python", "3.13", str(tree / ".venv")], tree)
    requirements = tree / ".venv/requirements.txt"
    requirements.write_text(pins)
    python = str(tree / ".venv/bin/python")
    _run(["uv", "pip", "install", "-q", "--python", python, "-r", str(requirements)], tree)
    _run(["uv", "pip", "install", "-q", "--no-deps", "--python", python, "-e", str(tree)], tree)


def by_id(task_id: str) -> dict[str, Any]:
    return next(t for t in load() if t["id"] == task_id)


def _pins(source: Path, fix: str, repo: Repo) -> str:
    """The change's locked test dependencies, as `mine.environment` judged the task with."""
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "tree"
        _run(["git", "worktree", "add", "-q", "--detach", str(tree), fix], source)
        try:
            exported = subprocess.run(
                [
                    *("uv", "export", "--frozen", "--group", "tests"),
                    *("--no-hashes", "--no-emit-project", "-q"),
                ],
                cwd=tree,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            _run(["git", "worktree", "remove", "--force", str(tree)], source)
    return exported.stdout if exported.returncode == 0 else "\n".join(repo.tests)


def _pytest(
    task: dict[str, Any], tree: Path, targets: list[str]
) -> subprocess.CompletedProcess[str]:
    repo = _repo(task)
    return subprocess.run(
        [str(tree / ".venv/bin/python"), "-m", "pytest", "-q", "-p", "no:cacheprovider", *targets],
        cwd=tree,
        env={
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "TMPDIR": "/tmp",
            "PYTHONPATH": str(tree / repo.import_root),
            "HOME": str(tree),
        },
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
        check=False,
    )


def grade(task: dict[str, Any], workdir: Path) -> tuple[bool, bool, str]:
    """(solved, nothing else broke, the end of the failing output). The upstream change's test
    directory replaces the one in `workdir` first, so tests the agent edited or removed count
    as upstream wrote them; tests the agent added stay and run too."""
    source = _clone(_repo(task))
    for path in git(source, "ls-tree", "-r", "--name-only", task["fix"], TESTS).splitlines():
        target = workdir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(
            subprocess.run(
                ["git", "show", f"{task['fix']}:{path}"],
                cwd=source,
                capture_output=True,
                check=True,
            ).stdout
        )
    hidden = _pytest(task, workdir, task["test_files"])
    suite = _pytest(task, workdir, [TESTS])
    failed = [p for p in (hidden, suite) if p.returncode]
    tail = "\n".join((p.stdout + p.stderr)[-600:] for p in failed)
    return hidden.returncode == 0, suite.returncode == 0, tail


def apply_fix(task: dict[str, Any], workdir: Path) -> None:
    """The upstream change itself, for validation: its files at the change commit."""
    source = _clone(_repo(task))
    changed = git(source, "diff", "--name-only", task["base"], task["fix"]).splitlines()
    for path in changed:
        target = workdir / path
        shown = subprocess.run(
            ["git", "show", f"{task['fix']}:{path}"], cwd=source, capture_output=True, check=False
        )
        if shown.returncode:  # deleted by the change
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shown.stdout)


@app.command()
def validate(
    split: Annotated[str | None, typer.Option(help="Holdout splits run only when named")] = None,
    tasks: Annotated[str | None, typer.Option(help="Comma-separated task ids")] = None,
) -> None:
    """Each task must be unsolved at its base and solved, with the whole suite passing, by the
    upstream change. A task that fails this cannot grade an agent."""
    bad = 0
    for task in select(split, tasks):
        with tempfile.TemporaryDirectory() as tmp:
            work = prepare(task, Path(tmp) / "work")
            h0, _, _ = grade(task, work)
            shutil.rmtree(work)
            work = prepare(task, Path(tmp) / "work")
            apply_fix(task, work)
            h1, r1, tail = grade(task, work)
        ok = not h0 and h1 and r1
        bad += not ok
        typer.echo(
            f"{'ok ' if ok else 'BAD'} {task['id']:22} base solved={h0} "
            f"fix solved={h1} fix suite={r1}"
        )
        if not ok:
            typer.echo(tail[-400:])
    raise typer.Exit(1 if bad else 0)


@app.command("list")
def list_tasks(
    split: Annotated[str | None, typer.Option(help="Holdout splits list only when named")] = None,
) -> None:
    """The tasks with their requests, as an agent would receive them."""
    for task in select(split):
        typer.echo(f"{task['id']:22} {task['split']:13} {task['request'][:70]}")


if __name__ == "__main__":
    app()
