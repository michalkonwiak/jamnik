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
from collections.abc import Callable, Generator, Sequence
from dataclasses import replace
from enum import StrEnum
from pathlib import Path

from jamnik import policy, rules, runners, sandbox, store, trust
from jamnik.behavior import Behavior, earlier, twin_of
from jamnik.compiler import is_known_command
from jamnik.ir import AddTest, Mode, Model, Observe, RunCommand, StayIn, TaskSpec
from jamnik.providers import check_env, redact
from jamnik.repo import LANG, SECRET, Repo, git_argv, is_test
from jamnik.runners import Outcome, narrow
from jamnik.selection import is_test_module, select, untested
from jamnik.tree import copy_packages, raw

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


class VerifyLevel(StrEnum):
    """How much evidence verification gathers, and so what it may claim (ADR 0024)."""

    # Only the tests that depend on the change, no run of the change's tests on the code before
    # it. Never a full confirmation: a finding says the full suite did not run.
    FAST = "fast"
    STANDARD = "standard"  # the full suite and the behavior delta
    DEEP = "deep"  # standard plus the model review, whatever the risk (headless runs)


class Basis(StrEnum):
    """What a finding rests on. Only `executed` and `static` can confirm or refute."""

    EXECUTED = "executed"  # a command ran; its exit code or output decides
    STATIC = "static"  # read from git, the diff, or the code
    OBSERVATION = "observation"  # needs a person to look; JAMNIK cannot check it
    MODEL = "model"  # a model's reading; never decides a verdict


class Finding(Model):
    """A verdict on one acceptance criterion or Definition of Done check, with what it rests
    on, what it does not show, and what the person can do about it."""

    id: str
    statement: str
    verdict: Verdict
    reason: str
    command: str | None = None
    basis: Basis = Basis.EXECUTED
    # An inconclusive finding that waits for the person's decision rather than for evidence.
    decision: bool = False
    limits: str = ""
    action: str = ""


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
    level: VerifyLevel = VerifyLevel.STANDARD

    @property
    def refuted(self) -> bool:
        return any(f.verdict is Verdict.REFUTED for f in (*self.criteria, *self.checks))


def _since_head(repo: Repo) -> bytes:
    return raw(repo.root, "diff", "HEAD", "--binary") if repo.git("rev-parse", "HEAD") else b""


def diff_sha256(repo: Repo, changed: tuple[str, ...]) -> str:
    """Hash of the tracked diff against HEAD plus untracked file contents. Secret-looking
    files contribute their path only, so their contents are never read."""
    h = hashlib.sha256(_since_head(repo))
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
    command: str,
    repo: Repo,
    timeout: int = TIMEOUT_S,
    tests: tuple[str, ...] = (),
    report: bool = False,
) -> Evidence:
    """Run one of the repository's check commands. Only a command trusted for the repository
    (or, in a run's worktree, for the repository the run came from) runs: `trust.require`
    raises `trust.Untrusted` otherwise, before anything executes. Where the OS allows it, the
    command runs confined (`sandbox.confine`): no network, writes only inside `repo.root`.
    Secret values from the environment are masked in the stored output, which can reach an
    agent's fix prompt. `tests` narrows a test command to those test files (`selection`); each
    must be a test module inside the repository, which the full command would collect too, so
    a narrowed run executes nothing the full command would not. `report` adds the runner's
    flags that change only what it prints (`runners.Runner.report_args`), so the names of the
    failed tests fit in the stored output."""
    trust.require(repo.root, command)
    argv = shlex.split(command)
    if tests:
        if not all(_test_module_on_disk(repo, t) for t in tests):
            raise ValueError(f"not test files of {repo.root}: {', '.join(tests)}")
        narrowed = narrow(command, tests, repo, report)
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


def _outcome(evidence: Evidence, runner: runners.Runner, whole: str) -> Outcome | str:
    """Which tests a narrowed run failed, or why that is unknown. A failing run whose output
    names no test fails as a whole: `whole` is the file it ran."""
    verdict, reason = _from_run(evidence)
    if verdict is Verdict.CONFIRMED:
        return Outcome(failed=(), unloadable=(), complete=True)
    if verdict is Verdict.INCONCLUSIVE:
        return reason
    parsed = runner.parse(evidence.tail) if runner.parse else None
    return parsed or Outcome(failed=(), unloadable=(whole,), complete=False)


def _old_tests(
    repo: Repo, timeout: int, runs: dict[str, Evidence], seen: dict[str, Outcome]
) -> rules.OldTests:
    """Runs the HEAD version of a test file against the changed code, as a twin file next to
    the original that is removed afterwards. HEAD is the code the user trusted, not the agent's,
    and the twin is a test module the full command would collect, so the trusted test command
    narrowed to it runs nothing new. None when the command cannot run single files. Each
    outcome is kept in `seen` for the behavior report."""
    command = repo.command("test")
    found = runners.detect(command.command, repo) if command else None

    def run_old(path: str, text: str) -> Outcome | None:
        twin = twin_of(path)
        target = repo.root / twin
        if command is None or found is None or target.exists() or not found.narrow((twin,)):
            return None
        try:
            target.write_text(text)
            evidence = run_command(
                command.command, repo, timeout, tests=(twin,), report=bool(found.runner.parse)
            )
        finally:
            target.unlink(missing_ok=True)
        runs[f"{command.command} (old {path})"] = evidence
        outcome = _outcome(evidence, found.runner, twin)
        if isinstance(outcome, str):
            return None
        seen[path] = outcome
        return outcome

    return run_old


CHECKOUT_S = 120
_TEST_DIR = re.compile(r"(?:^|/)(?:tests?|__tests__|spec)/")


def _behavior(
    repo: Repo,
    changed: tuple[str, ...],
    timeout: int,
    runs: dict[str, Evidence],
    old: dict[str, Outcome],
    run_added: bool = True,
) -> Behavior | None:
    """The behavior delta (`behavior.py`): earlier behavior from the old tests already run,
    untested files from the import graph, and added behavior from running the change's tests on
    HEAD. None when neither code nor an existing test changed."""
    code = [p for p in changed if not is_test(p) and Path(p).suffix in LANG]
    if not code and not old:
        return None
    altered: list[str] = []
    dropped: list[str] = []
    for path, outcome in old.items():
        c, r = earlier(path, outcome, rules.test_names(path, repo.text(path) or ""))
        altered += c
        dropped += r
    notes: list[str] = []
    added: tuple[str, ...] | None = ()
    added_files: tuple[str, ...] = ()
    if code and not run_added:
        added, notes = None, ["the change's tests were not run on the code before it (fast)"]
    elif code:
        result = _added(repo, changed, timeout, runs)
        if isinstance(result, str):
            added, notes = None, [result]
        else:
            added, added_files = result.failed, result.unloadable
            if not result.complete:
                notes.append("the output was cut short, so more tests may fail before the change")
    return Behavior(
        added=added,
        added_files=added_files,
        changed=tuple(altered),
        removed=tuple(dropped),
        untested=untested(repo, code),
        notes=tuple(notes),
    )


def _added(
    repo: Repo, changed: tuple[str, ...], timeout: int, runs: dict[str, Evidence]
) -> Outcome | str:
    """Run the change's test modules against the code at HEAD, or say why not."""
    modules = tuple(p for p in changed if is_test_module(p) and _test_module_on_disk(repo, p))
    command = repo.command("test")
    found = runners.detect(command.command, repo) if command else None
    head = repo.git("rev-parse", "HEAD")
    if not modules:
        return "no test changed, so no test shows what the change adds"
    if command is None or found is None or not found.narrow(modules):
        return "the test command cannot run single test files"
    if found.runner.parse is None:
        return f"JAMNIK does not read {found.runner.name} output yet"
    if not head:
        return "the repository has no HEAD commit to compare with"
    return _run_on_head(repo, head, command.command, found.runner, changed, modules, timeout, runs)


@contextlib.contextmanager
def checkout(repo: Repo, commit: str) -> Generator[Repo | None]:
    """A temporary git worktree of `commit` under JAMNIK's store, as a Repo with the same
    commands, or None when it cannot be checked out. Removed on exit. Checks run there confined
    and trusted through the origin repository, as in any run's worktree."""
    parent = store.db_path().parent / "before"
    parent.mkdir(parents=True, exist_ok=True)
    tree = Path(tempfile.mkdtemp(prefix=f"{repo.root.name}-", dir=parent))
    try:
        try:
            added = subprocess.run(
                git_argv("worktree", "add", "--detach", "-q", str(tree), commit),
                cwd=repo.root,
                capture_output=True,
                text=True,
                timeout=CHECKOUT_S,
                check=False,
            ).returncode
        except subprocess.TimeoutExpired:
            added = None
        if added == 0:
            copy_packages(repo.root, tree)
        yield replace(repo, root=tree) if added == 0 else None
    finally:
        repo.git("worktree", "remove", "--force", str(tree))
        shutil.rmtree(tree, ignore_errors=True)
        repo.git("worktree", "prune")


def failing_at(
    repo: Repo, commit: str, commands: Sequence[str], timeout: int = TIMEOUT_S
) -> list[str] | None:
    """Which of `commands` fail at `commit`, run in a temporary worktree of it; None when it
    cannot be checked out. A command that cannot finish there does not count as failing."""
    with checkout(repo, commit) as before:
        if before is None:
            return None
        failed: list[str] = []
        for command in commands:
            try:
                evidence = run_command(command, before, timeout)
            except trust.Untrusted:
                return None
            if _from_run(evidence)[0] is Verdict.REFUTED:
                failed.append(command)
        return failed


def _run_on_head(
    repo: Repo,
    head: str,
    command: str,
    runner: runners.Runner,
    changed: tuple[str, ...],
    modules: tuple[str, ...],
    timeout: int,
    runs: dict[str, Evidence],
) -> Outcome | str:
    """In a temporary worktree of HEAD that gets the change's test files and nothing else, the
    trusted test command narrowed to them runs confined."""
    with checkout(repo, head) as before:
        if before is None:
            return "could not check out HEAD in a temporary worktree"
        tree = before.root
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
            evidence = run_command(command, before, timeout, tests=modules, report=True)
        except trust.Untrusted as e:
            return str(e)
        runs[f"{command} (changed tests on HEAD)"] = evidence
        outcome = _outcome(evidence, runner, ", ".join(modules))
        if isinstance(outcome, Outcome) and not outcome.failed and not outcome.complete:
            return f"exit {evidence.exit_code}, and its output names no failing test"
        return outcome


CHECK_LIMITS = {
    "test": "Tests show only what they check; behavior no test exercises is not covered.",
    "lint": "Style and simple errors only.",
    "typecheck": "Types only.",
}


def _action(verdict: Verdict) -> str:
    if verdict is Verdict.REFUTED:
        return "Read the output: a fix turn, or you, must make it pass."
    if verdict is Verdict.INCONCLUSIVE:
        return "Run it where it can finish (see the reason), or check by hand."
    return ""


SLOW_S = 30.0


def _selected_first(
    command: str, repo: Repo, changed: tuple[str, ...], timeout: int, fast: bool = False
) -> Evidence | None:
    """When the full test command is slow, run the tests that depend on the change first, so a
    regression shows up without waiting for the whole suite. Only a failure is final: a pass
    still needs the full suite. None when the suite is fast or the scope is unknowable."""
    last = store.check_time(trust.origin(repo.root), command)
    if not fast and (last is None or last < SLOW_S):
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


RULE_LIMITS = {
    "Tests-intact": "Only test files that existed before the change are compared.",
    "Tests-edited": "The old test failing shows the behavior changed, not whether it should.",
    "Rules-boundary": "Only imports are read; calls through other modules are not seen.",
}
RULE_ACTIONS = {
    "Tests-intact": "Restore the tests, or drop the run.",
    "Tests-edited": "Read the edited tests: accept if that behavior was meant to change.",
    "Rules-protected": "Drop the run, or change jamnik.toml if the file may change.",
    "Rules-boundary": "Move the dependency to a module the boundary allows.",
    "Rules-size": "Split the task into smaller ones.",
    "Rules-approve": "Read the change to these files and approve it, or drop the run.",
    "Rules-gates": "Add the missing command to the repository.",
}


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
                basis=Basis.STATIC,
                limits="No project rule was checked.",
                action="Fix jamnik.toml in your repository.",
            )
        ]
    return [
        Finding(
            id=v.rule,
            statement=v.statement,
            verdict=Verdict.REFUTED if v.blocking else Verdict.INCONCLUSIVE,
            reason="; ".join(v.problems[:5])
            + (f"; and {len(v.problems) - 5} more" if len(v.problems) > 5 else ""),
            basis=Basis.EXECUTED if "old version" in " ".join(v.problems) else Basis.STATIC,
            decision=v.decision,
            limits=RULE_LIMITS.get(v.rule, ""),
            action=RULE_ACTIONS.get(v.rule, ""),
        )
        for v in rules.check(project, repo, changed, spec.raw, old_tests)
    ]


def _check(
    role: str,
    command: str,
    repo: Repo,
    changed: tuple[str, ...],
    timeout: int,
    level: VerifyLevel,
    runs: dict[str, Evidence],
    run: Callable[[str], Evidence],
) -> list[Finding]:
    """One Definition of Done check. For the test role, the tests that depend on the change run
    first when the suite is slow or the level is fast. A failure there is final. A pass is
    final only at the fast level, which then says the full suite did not run."""
    found = Finding(
        id=f"DoD-{role}",
        statement=f"`{command}` passes.",
        verdict=Verdict.INCONCLUSIVE,
        reason="",
        command=command,
        limits=CHECK_LIMITS.get(role, ""),
    )
    fast = level is VerifyLevel.FAST
    early = _selected_first(command, repo, changed, timeout, fast) if role == "test" else None
    if early:
        runs[f"{command} (selected)"] = early
        verdict, reason = _from_run(early)
        scope = f"on the {len(early.selected)} test files that depend on the change"
        if verdict is Verdict.REFUTED or fast:
            done = found.model_copy(
                update={
                    "verdict": verdict,
                    "reason": f"{reason} {scope}; the full suite was not run",
                    "action": _action(verdict),
                }
            )
            if verdict is Verdict.REFUTED:
                return [done]
            return [
                done.model_copy(update={"statement": f"`{command}` passes {scope}."}),
                Finding(
                    id="Level-fast",
                    statement="The full test suite ran.",
                    verdict=Verdict.INCONCLUSIVE,
                    reason=f"fast verification ran only the {len(early.selected)} test files that "
                    "depend on the change",
                    basis=Basis.STATIC,
                    limits="A test that reaches the change without importing it did not run.",
                    action="Run `jamnik verify` for the full suite before taking the change.",
                ),
            ]
    verdict, reason = _from_run(run(command))
    return [
        found.model_copy(update={"verdict": verdict, "reason": reason, "action": _action(verdict)})
    ]


def verify(
    spec: TaskSpec,
    compile_id: int,
    repo: Repo,
    timeout: int | None = None,
    level: VerifyLevel = VerifyLevel.STANDARD,
) -> Bundle:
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
                basis=Basis.STATIC,
            )
        )
    else:
        for role in policy.CHECK_ROLES:
            if c := repo.command(role):
                checks += _check(role, c.command, repo, changed, timeout, level, runs, run)
    # Someone who asked for the checks gets the checks: comparing behavior runs the tests again.
    if not policy.is_read_only(spec.kind) and spec.mode is not Mode.VERIFY:
        # Old tests only matter when the suite passes: a failing one goes back to the agent
        # anyway, and on a slow suite another run costs real time.
        suite_failed = any(c.id == "DoD-test" and c.verdict is Verdict.REFUTED for c in checks)
        old: dict[str, Outcome] = {}
        old_tests = None if suite_failed else _old_tests(repo, timeout, runs, old)
        checks += _rule_findings(spec, repo, changed, old_tests)
        if suite_failed:
            behavior = None
        elif level is VerifyLevel.FAST:
            behavior = _behavior(repo, changed, timeout, runs, old, run_added=False)
        else:
            behavior = _behavior(repo, changed, timeout, runs, old)
    else:
        behavior = None

    criteria: list[Finding] = []
    for c in spec.criteria:
        match c.check:
            case RunCommand(command=cmd) if is_known_command(cmd, repo):
                verdict, reason = _from_run(run(cmd))
                criteria.append(
                    Finding(
                        id=c.id,
                        statement=c.statement,
                        verdict=verdict,
                        reason=reason,
                        command=cmd,
                        action=_action(verdict),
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
                        action=f"Run `{cmd}` yourself if it matters.",
                    )
                )
            case AddTest():
                verdict, reason = _test_added(changed, repo, run)
                criteria.append(
                    Finding(
                        id=c.id,
                        statement=c.statement,
                        verdict=verdict,
                        reason=reason,
                        limits="Whether the new test checks the right thing is not judged.",
                        action=_action(verdict),
                    )
                )
            case StayIn() as limit:
                tests = [p for p in changed if limit.keep_tests and is_test(p)]
                at_head = (
                    repo.git("ls-tree", "-r", "--name-only", "HEAD", "--", *tests) if tests else ""
                )
                verdict, reason = _within(changed, limit, set(at_head.splitlines()))
                criteria.append(
                    Finding(
                        id=c.id,
                        statement=c.statement,
                        verdict=verdict,
                        reason=reason,
                        basis=Basis.STATIC,
                        action="Revert the files outside the scope, or drop the run."
                        if verdict is Verdict.REFUTED
                        else "",
                    )
                )
            case Observe(how=h):
                criteria.append(
                    Finding(
                        id=c.id,
                        statement=c.statement,
                        verdict=Verdict.INCONCLUSIVE,
                        reason=f"needs an observation: {h}",
                        basis=Basis.OBSERVATION,
                        action=f"Check by hand: {h}",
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
        level=level,
    )
