"""Select representative tasks from real repositories by a rule fixed before any candidate was
looked at (docs/VALIDATION.md, "Representative tasks"). No model calls; network only to clone.

    uv run python -m evals.real.mine            # writes evals/real/tasks.json and candidates.json

For each repository, newest first, a merged change is a candidate when it changes both source
and test files and its subject is not maintenance (STOP). A candidate becomes a task when the
change's own tests fail on the parent commit and pass on the change itself, and the project's
whole suite passes on the change. The first PER_REPO tasks per repository are kept; every third
is holdout. Every excluded candidate is recorded with the reason, so the selection can be
audited. The upstream code is never copied into JAMNIK: tasks name a URL and two commits.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).parent
CACHE = HERE / "cache"
CUTOFF = "2025-07-01"
PER_REPO = 10
TIMEOUT_S = 600
# Maintenance, not a change in behavior a user would ask for.
STOP = re.compile(
    r"^(deprecate|remove|drop|require|update|enable|merge|refactor|clean ?up|prepare|switch|"
    r"bump|renovate|ci\b|docs?\b|test python|python 3|typing|lint|wip)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Repo:
    name: str
    url: str
    license: str
    tests: tuple[str, ...]  # test dependencies when a commit has no lockfile
    import_root: str = "src"  # added to PYTHONPATH in a checkout


REPOS = (
    Repo(
        "werkzeug",
        "https://github.com/pallets/werkzeug",
        "BSD-3-Clause",
        ("cffi", "cryptography", "ephemeral-port-reserve", "pytest", "pytest-timeout", "watchdog"),
    ),
    Repo("click", "https://github.com/pallets/click", "BSD-3-Clause", ("pytest",)),
)


@dataclass
class Candidate:
    repo: str
    fix: str
    base: str
    subject: str
    date: str
    test_files: list[str] = field(default_factory=list[str])
    verdict: str = ""  # "task", or why it was excluded


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout


def candidates(repo: Repo) -> list[Candidate]:
    root = CACHE / repo.name
    out = []
    log = git(root, "log", f"--since={CUTOFF}", "--first-parent", "--format=%H%x09%cs%x09%s")
    for line in log.splitlines():
        sha, date, subject = line.split("\t", 2)
        files = git(root, "diff", "--name-only", f"{sha}^", sha).split()
        tests = [f for f in files if f.startswith("tests/") and f.endswith(".py")]
        source = [f for f in files if f.endswith(".py") and f.startswith(repo.import_root + "/")]
        if not (tests and source):
            continue
        c = Candidate(repo.name, sha, git(root, "rev-parse", f"{sha}^").strip(), subject, date)
        c.test_files = [f for f in tests if f in git(root, "ls-tree", "-r", "--name-only", sha)]
        if STOP.match(subject):
            c.verdict = "excluded: maintenance subject"
        out.append(c)
    return out


def environment(repo: Repo, tree: Path) -> Path:
    """The test dependencies pinned in the change's own lockfile, as the project's CI installs
    them; the repository's list when there is no lockfile. One environment per distinct set."""
    exported = subprocess.run(
        [
            "uv",
            "export",
            "--frozen",
            "--group",
            "tests",
            "--no-hashes",
            "--no-emit-project",
            "-q",
        ],
        cwd=tree,
        capture_output=True,
        text=True,
        check=False,
    )
    pins = exported.stdout if exported.returncode == 0 else "\n".join(repo.tests)
    env = CACHE / "envs" / f"{repo.name}-{sha256(pins.encode()).hexdigest()[:12]}"
    if not (env / "bin/python").exists():
        subprocess.run(["uv", "venv", "-q", "--python", "3.13", str(env)], check=True)
        requirements = env / "requirements.txt"
        requirements.write_text(pins)
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "-q",
                "--python",
                str(env / "bin/python"),
                "-r",
                str(requirements),
            ],
            check=True,
        )
    return env


def checkout(repo: Repo, sha: str, dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    root = CACHE / repo.name
    subprocess.run(["git", "worktree", "prune"], cwd=root, check=True)
    subprocess.run(
        ["git", "worktree", "add", "-q", "--detach", str(dest), sha], cwd=root, check=True
    )
    return dest


def pytest(repo: Repo, tree: Path, env: Path, targets: list[str]) -> int:
    try:
        return subprocess.run(
            [
                str(env / "bin/python"),
                "-m",
                "pytest",
                "-q",
                "-x",
                "-p",
                "no:cacheprovider",
                *targets,
            ],
            check=False,
            cwd=tree,
            env={
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                "TMPDIR": "/tmp",
                "PYTHONPATH": str(tree / repo.import_root),
                "HOME": str(tree),
            },
            capture_output=True,
            timeout=TIMEOUT_S,
        ).returncode
    except subprocess.TimeoutExpired:
        return -1


def judge(repo: Repo, c: Candidate) -> str:
    work = CACHE / "work"
    fixed = checkout(repo, c.fix, work / "fix")
    env = environment(repo, fixed)
    # Tests may read the package's own metadata (its version, entry points).
    installed = subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "-q",
            "--no-deps",
            "--python",
            str(env / "bin/python"),
            "-e",
            str(fixed),
        ],
        capture_output=True,
        check=False,
    )
    if installed.returncode:
        return "excluded: the project does not install at the change"
    if (after := pytest(repo, fixed, env, c.test_files)) != 0:
        return f"excluded: its tests fail on the change itself (pytest exit {after})"
    if (suite := pytest(repo, fixed, env, ["tests"])) != 0:
        return f"excluded: the suite fails on the change (pytest exit {suite})"
    base = checkout(repo, c.base, work / "base")
    for f in c.test_files:  # the change's tests, on the code before it
        (base / f).parent.mkdir(parents=True, exist_ok=True)
        (base / f).write_text(git(CACHE / repo.name, "show", f"{c.fix}:{f}"))
    before = pytest(repo, base, env, c.test_files)
    if before == 0:
        return "excluded: its tests pass before the change"
    if before not in (1, 2):
        return f"excluded: its tests cannot run before the change (pytest exit {before})"
    return "task"


def main() -> None:
    CACHE.mkdir(exist_ok=True)
    (CACHE / ".gitignore").write_text("*\n")
    audit: list[dict[str, object]] = []
    tasks: list[dict[str, object]] = []
    for repo in REPOS:
        if not (CACHE / repo.name).exists():
            subprocess.run(["git", "clone", "-q", repo.url, str(CACHE / repo.name)], check=True)
        kept = 0
        for c in candidates(repo):
            if kept < PER_REPO and not c.verdict:
                c.verdict = judge(repo, c)
                kept += c.verdict == "task"
                print(f"{repo.name:9} {c.fix[:9]} {c.verdict:55} {c.subject[:60]}", flush=True)
            elif not c.verdict:
                c.verdict = "not examined: enough tasks"
            audit.append(asdict(c))
            if c.verdict == "task":
                tasks.append(
                    {
                        "id": f"{repo.name}-{c.fix[:9]}",
                        "repo": repo.name,
                        "url": repo.url,
                        "license": repo.license,
                        "base": c.base,
                        "fix": c.fix,
                        "subject": c.subject,
                        "date": c.date,
                        "test_files": c.test_files,
                        "split": "real-holdout" if kept % 3 == 0 else "real",
                    }
                )
    (HERE / "candidates.json").write_text(json.dumps(audit, indent=2) + "\n")
    (HERE / "tasks.json").write_text(json.dumps(tasks, indent=2) + "\n")
    print(f"{len(tasks)} tasks from {len(audit)} candidates", file=sys.stderr)


if __name__ == "__main__":
    main()
