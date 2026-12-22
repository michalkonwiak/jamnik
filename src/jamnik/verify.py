"""Check a TaskSpec against the working tree and keep the evidence.

Only commands the repository defines are run, each once, without a shell. A verdict
comes from an exit code or from git, never from what an agent reported. A test to add is
met when a test file changed and the suite passes. A criterion that needs judgment
(something to observe) stays `inconclusive` and says why.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import replace
from enum import StrEnum
from pathlib import Path

from jamnik import policy, rules, sandbox, store, trust
from jamnik.compiler import is_known_command
from jamnik.ir import AddTest, Model, Observe, RunCommand, StayIn, TaskSpec
from jamnik.providers import check_env, redact
from jamnik.repo import LANG, SECRET, Repo, git_argv, is_test
from jamnik.selection import is_test_module, narrow, select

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
    sandbox: str = sandbox.NONE
    # The test files a run was narrowed to; empty for the full command.
    selected: tuple[str, ...] = ()


class Finding(Model):
    """A verdict on one acceptance criterion or Definition of Done check."""

    id: str
    statement: str
    verdict: Verdict
    reason: str
    command: str | None = None


class Behavior(Model):
    """What the change's own tests say it adds: the tests that fail on the code before it.
    Evidence for a person, never a verdict: a requested behavior and one nobody asked for look
    alike here, and only the request tells them apart."""

    # Test functions (parameters dropped) that fail on the code before the change. None when
    # this could not be determined; `note` says why.
    tests: tuple[str, ...] | None
    # Test files that could not even load on that code (they import what the change adds), so
    # each of their tests counts as new.
    modules: tuple[str, ...] = ()
    note: str = ""


class Bundle(Model):
    compile_id: int
    at: float
    head: str
    diff_sha256: str
    changed_files: tuple[str, ...]
    criteria: tuple[Finding, ...]
    checks: tuple[Finding, ...]
    runs: tuple[Evidence, ...]
    behavior: Behavior | None = None

    @property
    def refuted(self) -> bool:
        return any(f.verdict is Verdict.REFUTED for f in (*self.criteria, *self.checks))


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
            with p.open("rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
    return h.hexdigest()


def _execute(
    argv: list[str], cwd: Path, env: dict[str, str], timeout: int
) -> tuple[int | None, str]:
    """Run a check in its own session with no stdin and no controlling terminal, so it cannot
    prompt the user (a `sudo` password, say). Output goes to an unlinked file, not a pipe, so a
    background process holding it open cannot stall JAMNIK. When the check ends or times out,
    its whole process group is killed: nothing it left running may change the tree after the
    verdict. Returns the exit code (None on timeout) and the output."""
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            code: int | None = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        out.seek(0)
        return code, out.read().decode(errors="replace")


def run_command(
    command: str, repo: Repo, timeout: int = TIMEOUT_S, tests: tuple[str, ...] = ()
) -> Evidence:
    """Run one of the repository's check commands. Only a command trusted for the repository
    (or, in a run's worktree, for the repository the run came from) runs: `trust.require`
    raises `trust.Untrusted` otherwise, before anything executes. Where the OS allows it, the
    command runs confined (`sandbox.confine`): no network, writes only inside `repo.root`.
    Secret values from the environment are masked in the stored output, which can reach an
    agent's fix prompt. `tests` narrows a test command to those test files (`selection`); each
    must be a test module inside the repository, which the full command would collect too, so
    a narrowed run executes nothing the full command would not."""
    trust.require(repo.root, command)
    argv = shlex.split(command)
    if tests:
        if not all(_test_module_on_disk(repo, t) for t in tests):
            raise ValueError(f"not test files of {repo.root}: {', '.join(tests)}")
        narrowed = narrow(command, tests, repo)
        if narrowed is None:
            raise ValueError(f"`{command}` cannot run single test files")
        argv = narrowed
    start = time.monotonic()
    env = check_env()
    try:
        with sandbox.confine(argv, repo.root, env) as box:
            code, output = _execute(box.argv, repo.root, box.env, timeout)
    except (OSError, ValueError, sandbox.Unavailable) as e:
        return Evidence(command=command, exit_code=None, seconds=0.0, tail=str(e), selected=tests)
    seconds = time.monotonic() - start
    if not tests and code is not None:
        store.record_check_time(trust.origin(repo.root), command, seconds)
    return Evidence(
        command=command,
        exit_code=code,
        seconds=seconds,
        tail=redact(output, env)[-TAIL_CHARS:],
        timed_out=code is None,
        sandbox=box.kind,
        selected=tests,
    )


def _test_module_on_disk(repo: Repo, path: str) -> bool:
    relative = Path(path)
    return (
        not path.startswith("-")
        and not relative.is_absolute()
        and ".." not in relative.parts
        and is_test_module(path)
        and (repo.root / relative).is_file()
    )


def _old_tests(repo: Repo, timeout: int, runs: dict[str, Evidence]) -> rules.OldTests:
    """Runs the HEAD version of a test file against the changed code, as a twin file next to
    the original that is removed afterwards. HEAD is the code the user trusted, not the agent's,
    and the twin is a test module the full command would collect, so the trusted test command
    narrowed to it runs nothing new. None when the command cannot run single files."""
    command = repo.command("test")

    def passes(path: str, text: str) -> bool | None:
        head, dot, rest = Path(path).name.partition(".")
        twin = str(Path(path).with_name(f"{head}__jamnik_before{dot}{rest}"))
        target = repo.root / twin
        if command is None or target.exists() or narrow(command.command, (twin,), repo) is None:
            return None
        try:
            target.write_text(text)
            evidence = run_command(command.command, repo, timeout, tests=(twin,))
        finally:
            target.unlink(missing_ok=True)
        runs[f"{command.command} (old {path})"] = evidence
        verdict, _ = _from_run(evidence)
        return {Verdict.CONFIRMED: True, Verdict.REFUTED: False}.get(verdict)

    return passes


CHECKOUT_S = 120
_TEST_DIR = re.compile(r"(?:^|/)(?:tests?|__tests__|spec)/")
_PYTEST_LINE = re.compile(r"^(FAILED|ERROR) (\S+?)(?:\[[^\]\s]*\])?(?: - .*)?$", re.MULTILINE)


def _behavior(
    repo: Repo, changed: tuple[str, ...], timeout: int, runs: dict[str, Evidence]
) -> Behavior | None:
    """Run the change's changed test files against the code at HEAD, in a temporary worktree
    that gets those files and nothing else from the change. A test that fails there checks
    something the change made true. None when no code changed. The trusted test command,
    narrowed to those files, runs confined in the worktree as in any run's worktree."""
    if not any(not is_test(p) and Path(p).suffix in LANG for p in changed):
        return None
    modules = tuple(p for p in changed if is_test_module(p) and _test_module_on_disk(repo, p))
    command = repo.command("test")
    head = repo.git("rev-parse", "HEAD")
    if not modules:
        why = "no test changed, so no test shows what the change adds"
    elif command is None or "pytest" not in command.command:
        why = "only pytest output is read for this so far"
    elif narrow(command.command, modules, repo) is None:
        why = f"`{command.command}` cannot run single test files"
    elif not head:
        why = "the repository has no HEAD commit to compare with"
    else:
        return _run_on_head(repo, head, command.command, changed, modules, timeout, runs)
    return Behavior(tests=None, note=why)


def _run_on_head(
    repo: Repo,
    head: str,
    command: str,
    changed: tuple[str, ...],
    modules: tuple[str, ...],
    timeout: int,
    runs: dict[str, Evidence],
) -> Behavior:
    parent = store.db_path().parent / "before"
    parent.mkdir(parents=True, exist_ok=True)
    tree = Path(tempfile.mkdtemp(prefix=f"{repo.root.name}-", dir=parent))
    try:
        try:
            added = subprocess.run(
                git_argv("worktree", "add", "--detach", "-q", str(tree), head),
                cwd=repo.root,
                capture_output=True,
                text=True,
                timeout=CHECKOUT_S,
                check=False,
            ).returncode
        except subprocess.TimeoutExpired:
            added = None
        if added != 0:
            return Behavior(tests=None, note="could not check out HEAD in a temporary worktree")
        for path in changed:
            if not (is_test(path) or _TEST_DIR.search(path)):
                continue
            target = tree / path
            if not target.parent.resolve().is_relative_to(tree.resolve()):
                continue  # a link committed at HEAD would lead the copy out of the worktree
            text = repo.text(path)
            if text is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
        try:
            evidence = run_command(command, replace(repo, root=tree), timeout, tests=modules)
        except trust.Untrusted as e:
            return Behavior(tests=None, note=str(e))
        runs[f"{command} (changed tests on HEAD)"] = evidence
        return _read_pytest(evidence)
    finally:
        repo.git("worktree", "remove", "--force", str(tree))
        shutil.rmtree(tree, ignore_errors=True)
        repo.git("worktree", "prune")


def _read_pytest(evidence: Evidence) -> Behavior:
    if evidence.timed_out or evidence.exit_code is None:
        return Behavior(tests=None, note=f"the run did not finish: {_from_run(evidence)[1]}")
    if evidence.exit_code == 0:
        return Behavior(tests=())
    if evidence.sandbox != sandbox.NONE and (denial := sandbox.blocked(evidence.tail)):
        return Behavior(tests=None, note=f"the check sandbox may have blocked the run ({denial!r})")
    note = (
        ""
        if "short test summary info" in evidence.tail
        else "the output was cut short, so more tests may fail before the change"
    )
    tests: list[str] = []
    modules: list[str] = []
    for kind, name in _PYTEST_LINE.findall(evidence.tail):
        if "::" in name:
            tests.append(name)
        elif kind == "ERROR":
            modules.append(name)
    if not tests and not modules:
        return Behavior(
            tests=None, note=f"exit {evidence.exit_code}, and its output names no failing test"
        )
    return Behavior(
        tests=tuple(dict.fromkeys(tests)), modules=tuple(dict.fromkeys(modules)), note=note
    )


SLOW_S = 30.0


def _selected_first(
    command: str, repo: Repo, changed: tuple[str, ...], timeout: int
) -> Evidence | None:
    """When the full test command is slow, run the tests that depend on the change first, so a
    regression shows up without waiting for the whole suite. Only a failure is final: a pass
    still needs the full suite. None when the suite is fast or the scope is unknowable."""
    last = store.check_time(trust.origin(repo.root), command)
    if last is None or last < SLOW_S:
        return None
    chosen = select(repo, list(changed))
    if not chosen.tests or narrow(command, chosen.tests, repo) is None:
        return None
    return run_command(command, repo, timeout, tests=chosen.tests)


def _from_run(ev: Evidence) -> tuple[Verdict, str]:
    if ev.timed_out:
        return Verdict.INCONCLUSIVE, f"timed out after {ev.seconds:.0f}s"
    if ev.exit_code is None:
        return Verdict.INCONCLUSIVE, f"could not start: {ev.tail}"
    if ev.exit_code == 0:
        return Verdict.CONFIRMED, "exit 0"
    if ev.sandbox != sandbox.NONE and (denial := sandbox.blocked(ev.tail)):
        # Not refuted: a fix turn cannot repair what the sandbox refused.
        return Verdict.INCONCLUSIVE, (
            f"exit {ev.exit_code}, output says {denial!r}: the check sandbox may have blocked"
            f" network or file access; if this check needs it, run with {sandbox.MODE_ENV}=off"
        )
    return Verdict.REFUTED, f"exit {ev.exit_code}"


def _test_added(
    changed: tuple[str, ...], repo: Repo, run: Callable[[str], Evidence]
) -> tuple[Verdict, str]:
    """A test criterion is met when a test file changed and the test suite passes. Whether the
    new test checks the right thing stays a judgment the evidence cannot make."""
    tests = [p for p in changed if is_test(p)]
    if not tests:
        return Verdict.REFUTED, "no test file was added or changed"
    shown = ", ".join(tests[:3])
    command = repo.command("test")
    if command is None:
        return Verdict.INCONCLUSIVE, f"{shown} changed, but the repository defines no test command"
    verdict, reason = _from_run(run(command.command))
    if verdict is Verdict.CONFIRMED:
        return verdict, f"{shown} changed and `{command.command}` passes"
    return verdict, f"{shown} changed; `{command.command}`: {reason}"


def _within(
    changed: tuple[str, ...], limit: StayIn, tests_at_head: set[str]
) -> tuple[Verdict, str]:
    """A scope the user stated holds when no changed path breaks any of its limits. Frozen tests
    are the test files that existed before the change; adding a new test is allowed."""

    def under(path: str, roots: tuple[str, ...]) -> bool:
        return any(path == r or path.startswith(f"{r}/") for r in roots)

    broken = [
        *(
            f"outside the stated scope: {p}"
            for p in changed
            if limit.allowed and not under(p, limit.allowed)
        ),
        *(f"protected path changed: {p}" for p in changed if under(p, limit.forbidden)),
        *(f"test file changed: {p}" for p in changed if p in tests_at_head),
    ]
    if broken:
        return Verdict.REFUTED, "; ".join(broken[:5])
    return Verdict.CONFIRMED, f"changed only {', '.join(changed)}" if changed else "no file changed"


def _rule_findings(
    spec: TaskSpec, repo: Repo, changed: tuple[str, ...], old_tests: rules.OldTests | None
) -> list[Finding]:
    """The project's rules (`jamnik.toml`), read from the trusted repository rather than the
    tree under check, so an agent cannot loosen them. A broken rule refutes the change; a
    change that needs approval, or a missing quality gate, leaves it undecided."""
    try:
        project = rules.load(trust.origin(repo.root))
    except rules.RulesError as e:
        return [
            Finding(
                id="Rules",
                statement="jamnik.toml can be read.",
                verdict=Verdict.INCONCLUSIVE,
                reason=str(e),
            )
        ]
    return [
        Finding(
            id=v.rule,
            statement=v.statement,
            verdict=Verdict.REFUTED if v.blocking else Verdict.INCONCLUSIVE,
            reason="; ".join(v.problems[:5])
            + (f"; and {len(v.problems) - 5} more" if len(v.problems) > 5 else ""),
        )
        for v in rules.check(project, repo, changed, spec.raw, old_tests)
    ]


def verify(spec: TaskSpec, compile_id: int, repo: Repo, timeout: int | None = None) -> Bundle:
    runs: dict[str, Evidence] = {}
    timeout = TIMEOUT_S if timeout is None else timeout

    def run(command: str) -> Evidence:
        if command not in runs:
            runs[command] = run_command(command, repo, timeout)
        return runs[command]

    changed = tuple(repo.changed())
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
                if role == "test" and (early := _selected_first(c.command, repo, changed, timeout)):
                    runs[f"{c.command} (selected)"] = early
                    verdict, reason = _from_run(early)
                    if verdict is Verdict.REFUTED:
                        reason = (
                            f"{reason} on the {len(early.selected)} test files that depend on the "
                            "change; the full suite was not run"
                        )
                        checks.append(
                            Finding(
                                id=f"DoD-{role}",
                                statement=f"`{c.command}` passes.",
                                verdict=verdict,
                                reason=reason,
                                command=c.command,
                            )
                        )
                        continue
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

    if not policy.is_read_only(spec.kind):
        # Old tests only matter when the suite passes: a failing one goes back to the agent
        # anyway, and on a slow suite another run costs real time.
        suite_failed = any(c.id == "DoD-test" and c.verdict is Verdict.REFUTED for c in checks)
        old_tests = None if suite_failed else _old_tests(repo, timeout, runs)
        checks += _rule_findings(spec, repo, changed, old_tests)
        behavior = None if suite_failed else _behavior(repo, changed, timeout, runs)
    else:
        behavior = None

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
            case AddTest():
                verdict, reason = _test_added(changed, repo, run)
                criteria.append(
                    Finding(id=c.id, statement=c.statement, verdict=verdict, reason=reason)
                )
            case StayIn() as limit:
                tests = [p for p in changed if limit.keep_tests and is_test(p)]
                at_head = (
                    repo.git("ls-tree", "-r", "--name-only", "HEAD", "--", *tests) if tests else ""
                )
                verdict, reason = _within(changed, limit, set(at_head.splitlines()))
                criteria.append(
                    Finding(id=c.id, statement=c.statement, verdict=verdict, reason=reason)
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
        behavior=behavior,
    )
