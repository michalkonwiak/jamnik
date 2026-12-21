"""Check a TaskSpec against the working tree and keep the evidence.

Only commands the repository defines are run, each once, without a shell. A verdict
comes from an exit code or from git, never from what an agent reported: a criterion that
needs judgment (a test to add, something to observe) stays `inconclusive` and says why.
"""

from __future__ import annotations

import hashlib
import os
import shlex
import subprocess
import time
from enum import StrEnum

from jamnik import policy
from jamnik.compiler import is_known_command
from jamnik.ir import AddTest, Model, Observe, RunCommand, TaskSpec
from jamnik.repo import SECRET, Repo

TAIL_CHARS = 1500
TIMEOUT_S = 600


class Verdict(StrEnum):
    CONFIRMED = "confirmed"
    REFUTED = "refuted"
    INCONCLUSIVE = "inconclusive"


class Evidence(Model):
    """One command run: what ran, how it ended, and the end of its output."""

    command: str
    exit_code: int | None
    seconds: float
    tail: str
    timed_out: bool = False


class Finding(Model):
    """A verdict on one acceptance criterion or Definition of Done check."""

    id: str
    statement: str
    verdict: Verdict
    reason: str
    command: str | None = None


class Bundle(Model):
    compile_id: int
    at: float
    head: str
    diff_sha256: str
    changed_files: tuple[str, ...]
    criteria: tuple[Finding, ...]
    checks: tuple[Finding, ...]
    runs: tuple[Evidence, ...]

    @property
    def refuted(self) -> bool:
        return any(f.verdict is Verdict.REFUTED for f in (*self.criteria, *self.checks))


def changed_files(repo: Repo) -> tuple[str, ...]:
    out = repo.git("status", "--porcelain", "--untracked-files=all")
    return tuple(sorted(line[3:] for line in out.splitlines() if line))


def diff_sha256(repo: Repo, changed: tuple[str, ...]) -> str:
    """Hash of the tracked diff against HEAD plus untracked file contents. Secret-looking
    files contribute their path only, so their contents are never read."""
    h = hashlib.sha256(repo.git("diff", "HEAD", "--no-ext-diff", "--binary").encode())
    tracked = set(repo.git("ls-files").splitlines())
    for path in changed:
        if path in tracked:
            continue
        h.update(path.encode())
        p = repo.root / path
        if not SECRET.search(path) and p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


def run_command(command: str, repo: Repo, timeout: int = TIMEOUT_S) -> Evidence:
    env = dict(os.environ)
    env.pop("VIRTUAL_ENV", None)
    start = time.monotonic()
    try:
        out = subprocess.run(
            shlex.split(command),
            cwd=repo.root,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        # TimeoutExpired carries bytes even when the call asked for text.
        tail = ((e.stdout or b"") + (e.stderr or b"")).decode(errors="replace")
        return Evidence(
            command=command,
            exit_code=None,
            seconds=time.monotonic() - start,
            tail=tail[-TAIL_CHARS:],
            timed_out=True,
        )
    except OSError as e:
        return Evidence(command=command, exit_code=None, seconds=0.0, tail=str(e))
    return Evidence(
        command=command,
        exit_code=out.returncode,
        seconds=time.monotonic() - start,
        tail=(out.stdout + out.stderr)[-TAIL_CHARS:],
    )


def _from_run(ev: Evidence) -> tuple[Verdict, str]:
    if ev.timed_out:
        return Verdict.INCONCLUSIVE, f"timed out after {ev.seconds:.0f}s"
    if ev.exit_code is None:
        return Verdict.INCONCLUSIVE, f"could not start: {ev.tail}"
    if ev.exit_code == 0:
        return Verdict.CONFIRMED, "exit 0"
    return Verdict.REFUTED, f"exit {ev.exit_code}"


def verify(spec: TaskSpec, compile_id: int, repo: Repo, timeout: int = TIMEOUT_S) -> Bundle:
    runs: dict[str, Evidence] = {}

    def run(command: str) -> Evidence:
        if command not in runs:
            runs[command] = run_command(command, repo, timeout)
        return runs[command]

    changed = changed_files(repo)
    checks: list[Finding] = []
    if policy.is_read_only(spec.kind):
        verdict = Verdict.REFUTED if changed else Verdict.CONFIRMED
        checks.append(
            Finding(
                id="DoD-readonly",
                statement="No file in the repository was modified.",
                verdict=verdict,
                reason=f"changed: {', '.join(changed)}" if changed else "working tree is clean",
            )
        )
    else:
        for role in policy.CHECK_ROLES:
            if c := repo.command(role):
                verdict, reason = _from_run(run(c.command))
                checks.append(
                    Finding(
                        id=f"DoD-{role}",
                        statement=f"`{c.command}` passes.",
                        verdict=verdict,
                        reason=reason,
                        command=c.command,
                    )
                )

    criteria: list[Finding] = []
    for c in spec.criteria:
        match c.check:
            case RunCommand(command=cmd) if is_known_command(cmd, repo):
                verdict, reason = _from_run(run(cmd))
                criteria.append(
                    Finding(
                        id=c.id, statement=c.statement, verdict=verdict, reason=reason, command=cmd
                    )
                )
            case RunCommand(command=cmd):
                criteria.append(
                    Finding(
                        id=c.id,
                        statement=c.statement,
                        verdict=Verdict.INCONCLUSIVE,
                        reason="the repository does not define this command, so JAMNIK did not run it",
                        command=cmd,
                    )
                )
            case AddTest(description=d):
                criteria.append(
                    Finding(
                        id=c.id,
                        statement=c.statement,
                        verdict=Verdict.INCONCLUSIVE,
                        reason=f"needs a test that JAMNIK cannot map yet: {d}",
                    )
                )
            case Observe(how=h):
                criteria.append(
                    Finding(
                        id=c.id,
                        statement=c.statement,
                        verdict=Verdict.INCONCLUSIVE,
                        reason=f"needs an observation: {h}",
                    )
                )

    return Bundle(
        compile_id=compile_id,
        at=time.time(),
        head=repo.git("rev-parse", "HEAD"),
        diff_sha256=diff_sha256(repo, changed),
        changed_files=changed,
        criteria=tuple(criteria),
        checks=tuple(checks),
        runs=tuple(runs.values()),
    )
