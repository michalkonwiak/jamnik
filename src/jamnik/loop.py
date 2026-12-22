"""The headless loop: execute a spec in a worktree, verify, fix what failed, review if risky.

    compile -> worktree -> execute -> verify --refuted--> fix (same session) -> verify ...
                                         \\--passed, high risk--> review (findings to the user)
                                          \\--passed--> commit to the run's branch

The orchestrator owns proof. The agent edits; `verify` decides from exit codes, and only a
refuted check or a high-risk task costs another model turn. Every phase ends in a checkpoint,
so `resume` continues a run after a crash from the last finished phase. A phase that was cut
off mid-call runs again and sees the worktree as the interrupted call left it.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path

from pydantic import Field

from jamnik import policy, store, trust
from jamnik.agents import Agent, Turn, command_prefixes
from jamnik.backends import Backend, BackendError, Usage
from jamnik.compiler import strict_schema
from jamnik.config import Choice
from jamnik.ir import Assumption, Kind, Model, Risk, TaskSpec
from jamnik.render import Target, render
from jamnik.repo import SECRET, SKIP_DIRS, Repo, git_argv, scan
from jamnik.trace import Tracer
from jamnik.verify import Bundle, Verdict, VerifyLevel, failing_at, verify

TARGETS = {"codex": Target.CODEX, "claude": Target.CLAUDE}
DIFF_CHARS = 20_000


class Phase(StrEnum):
    BASELINE = "baseline"
    EXECUTE = "execute"
    VERIFY = "verify"
    FIX = "fix"
    REVIEW = "review"
    FINISH = "finish"
    DONE = "done"


class Status(StrEnum):
    RUNNING = "running"
    VERIFIED = "verified"
    REFUTED = "refuted"
    INCONCLUSIVE = "inconclusive"
    OVER_BUDGET = "over_budget"
    FAILED = "failed"


class Limits(Model):
    max_rounds: int = 2
    max_tokens: int = 2_000_000
    max_usd: float | None = None
    # How much evidence verification gathers; None picks it from the spec's risk (`level_for`).
    level: VerifyLevel | None = None


class Closed(StrEnum):
    """What the user did with a finished run. A closed run has no worktree or branch."""

    TAKEN = "taken"
    DROPPED = "dropped"


class ReviewFinding(Model):
    file: str
    problem: str


class Review(Model):
    approve: bool
    findings: list[ReviewFinding]


class RunState(Model):
    id: int
    repo: str
    compile_id: int
    agent: str
    # What JAMNIK asked for. `models` is what the CLI said it used; empty when it does not say.
    model: str | None
    effort: str | None = None
    models: list[str] = Field(default_factory=list[str])
    # Who does the deep level's review. None: the agent's own provider and model.
    reviewer: Choice | None = None
    user_tools: bool = False
    worktree: str
    branch: str
    base: str
    limits: Limits
    phase: Phase = Phase.EXECUTE
    status: Status = Status.RUNNING
    session: str | None = None
    # The CLI's last report that covered the whole session, to tell a resumed turn's share.
    session_usage: Usage | None = None
    rounds: int = 0
    reviewed: bool = False
    tokens: int = 0
    cost_usd: float = 0.0
    agent_seconds: float = 0.0
    bundle: Bundle | None = None
    verified_tree: str | None = None
    review: Review | None = None
    feedback: str | None = None
    commit: str | None = None
    message: str | None = None
    note: str | None = None
    evidence_ids: list[int] = Field(default_factory=list[int])
    preexisting: list[str] = Field(default_factory=list[str])
    # Checks already run at the base commit to learn whether they failed before the run.
    baselined: list[str] = Field(default_factory=list[str])
    closed: Closed | None = None


REVIEW_SYSTEM = """You review a change made by a coding agent against its task spec.
The repository's checks already passed; do not repeat them. Look for what checks miss:
a requirement or business rule from the spec that the diff does not meet, a change outside
the task's scope, a security or data-loss risk, or a missing test for new behavior.
The project's business rules that the spec cites are quoted under <rules>. A diff that breaks
one of them is a finding even when every check passed: quote the rule and the line of the diff.
Approve when you find none. Each finding names the file and the problem in one sentence."""
RULE_CHARS = 1500  # per cited rule section


def review_prompt(spec: TaskSpec, diff: str, origin: Path) -> str:
    """What the reviewer reads: the spec, the full text of the doc sections it cites, and the
    diff. The rules come from the trusted origin repository, so an agent that edits the docs in
    its worktree cannot change what its work is judged against."""
    cited = {f.source for f in spec.facts if f.id.startswith("D")}
    rules = [
        f"### {s.heading} ({s.path}:{s.line})\n{(s.body or '')[:RULE_CHARS]}"
        for s in scan(origin).doc_sections
        if f"{s.path}:{s.line}" in cited
    ]
    parts = [f"<spec>\n{render(spec, Target.MARKDOWN)}\n</spec>"]
    if rules:
        parts.append("<rules>\n" + "\n\n".join(rules) + "\n</rules>")
    parts.append(f"<diff>\n{diff}\n</diff>")
    return "\n\n".join(parts)


def git(cwd: str | Path, *args: str) -> str:
    out = subprocess.run(git_argv(*args), cwd=cwd, capture_output=True, text=True, check=True)
    return out.stdout.strip()


def worktree_root() -> Path:
    return store.db_path().parent / "worktrees"


class RunBusy(Exception):
    """Another live process is driving this run."""


def lock_path(run_id: int) -> Path:
    return store.db_path().parent / "locks" / f"run-{run_id}.pid"


def holder(run_id: int) -> int | None:
    """The live process driving this run, or None when nobody is (never started, finished, or
    the process died: an interrupted run)."""
    try:
        pid = int(lock_path(run_id).read_text())
    except (OSError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        return pid
    return pid


@contextmanager
def claimed(run_id: int) -> Generator[None]:
    """Hold the run's lock while driving it, so two processes never drive one worktree. A lock
    left by a dead process is taken over."""
    path = lock_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    if (pid := holder(run_id)) is not None:
        raise RunBusy(f"run #{run_id} is in progress in process {pid}")
    path.unlink(missing_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as e:
        raise RunBusy(f"run #{run_id} is in progress in another process") from e
    with os.fdopen(fd, "w") as f:
        f.write(str(os.getpid()))
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def start(
    spec: TaskSpec,
    compile_id: int,
    repo: Repo,
    agent_name: str,
    model: str | None,
    limits: Limits,
    user_tools: bool = False,
    effort: str | None = None,
    reviewer: Choice | None = None,
) -> RunState:
    """Reserve a run, create its worktree on a new branch from HEAD, and checkpoint."""
    if not repo.is_git:
        raise ValueError("a headless run needs a git repository with at least one commit")
    trust.require(repo.root)
    run_id = store.new_run(repo.root)
    base = git(repo.root, "rev-parse", "HEAD")
    branch = f"jamnik/run-{run_id}"
    path = worktree_root() / f"{repo.root.name}-{run_id}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git(repo.root, "worktree", "add", "-q", "-b", branch, str(path), base)
    state = RunState(
        id=run_id,
        repo=str(repo.root),
        compile_id=compile_id,
        agent=agent_name,
        model=model,
        effort=effort,
        reviewer=reviewer,
        user_tools=user_tools,
        worktree=str(path),
        branch=branch,
        base=base,
        limits=limits,
    )
    save(state)
    return state


def save(state: RunState) -> None:
    store.save_run(state.id, state.status, state.model_dump_json())


def load(repo: Path, run_id: int) -> RunState | None:
    raw = store.load_run(repo, run_id)
    return RunState.model_validate_json(raw) if raw and raw != "{}" else None


def drive(
    state: RunState, spec: TaskSpec, agent: Agent, reviewer: Backend | None = None
) -> RunState:
    """Advance the run one phase at a time until it reaches a final status."""
    tracer = Tracer(state.id)
    with claimed(state.id):
        while state.status is Status.RUNNING:
            with tracer.span(f"jamnik.{state.phase}", run=state.id, round=state.rounds) as attrs:
                state = _step(state, spec, agent, reviewer)
                attrs |= {"status": state.status, "tokens": state.tokens}
            save(state)
    return state


def _step(state: RunState, spec: TaskSpec, agent: Agent, reviewer: Backend | None) -> RunState:
    try:
        return _phase(state, spec, agent, reviewer)
    except trust.Untrusted as e:
        # Trust was revoked, or the repository or worktree changed, mid-run. The run stops
        # with its checkpoint; nothing else executes.
        return state.model_copy(update={"status": Status.FAILED, "note": str(e)})


def _phase(state: RunState, spec: TaskSpec, agent: Agent, reviewer: Backend | None) -> RunState:
    match state.phase:
        case Phase.BASELINE:
            # Runs checkpointed before the baseline became lazy (ADR 0024).
            return state.model_copy(update={"phase": Phase.EXECUTE})
        case Phase.EXECUTE | Phase.FIX:
            return _agent_turn(state, agent, _prompt(state, spec), spec)
        case Phase.VERIFY:
            return _verify(state, spec, reviewer)
        case Phase.REVIEW:
            return _review(state, spec, reviewer)
        case Phase.FINISH:
            return _finish(state, spec)
        case Phase.DONE:
            return state


def _prompt(state: RunState, spec: TaskSpec) -> str:
    """The spec for a first turn, only the feedback for a resumed one. Without a session to
    resume, a fix turn starts fresh and needs both."""
    unattended = policy.workflow(spec.kind, spec.risk, unattended=True)
    task = render(
        spec.model_copy(
            update={"workflow": unattended, "questions": (), "assumptions": _decide(spec)}
        ),
        TARGETS[state.agent],
    )
    if state.phase is Phase.EXECUTE:
        return task
    if state.session:
        return state.feedback or ""
    return f"{task}\n\n{state.feedback or ''}"


def _decide(spec: TaskSpec) -> tuple[Assumption, ...]:
    """Nobody can answer a question during a headless run. An agent told to ask first asks,
    changes nothing, and the run ends with no result (in the benchmark pilots, questions cost
    first passes). So each open question becomes an assumption the agent settles, conservatively,
    and names in its reply, where the user reviews it before taking the change."""
    decided = tuple(
        Assumption(
            text=f"{q.text} Nobody can answer during this run: choose the reading that changes the "
            "least"
            + (f" (options: {' | '.join(q.options)})" if q.options else "")
            + " and state your choice in your final message.",
            reason="open question in a headless run",
        )
        for q in spec.questions
    )
    return (*spec.assumptions, *decided)


def _over_budget(state: RunState) -> bool:
    cap = state.limits
    return state.tokens >= cap.max_tokens or (
        cap.max_usd is not None and state.cost_usd >= cap.max_usd
    )


def _agent_turn(state: RunState, agent: Agent, prompt: str, spec: TaskSpec) -> RunState:
    if _over_budget(state):
        return state.model_copy(
            update={"status": Status.OVER_BUDGET, "note": "token or cost cap reached"}
        )
    repo = scan(Path(state.worktree))
    allowed = command_prefixes(
        [c.command for role in policy.CHECK_ROLES if (c := repo.command(role))]
    )
    turn: Turn
    if state.session and state.phase is Phase.FIX:
        turn = agent.resume(state.session, prompt, state.worktree, allowed)
    else:
        turn = agent.start(prompt, state.worktree, allowed)
    usage = turn.usage
    if turn.session_usage and state.session_usage and state.phase is Phase.FIX:
        usage = usage.since(state.session_usage)
    store.record_call(
        Path(state.repo),
        "fix" if state.phase is Phase.FIX else "implement",
        agent.name,
        agent.model,
        agent.effort,
        usage,
        ok=not turn.error,
        run_id=state.id,
        compile_id=state.compile_id,
    )
    update = {
        "session": turn.session or state.session,
        "session_usage": turn.usage if turn.session_usage else None,
        "models": list(dict.fromkeys([*state.models, *usage.models])),
        "tokens": state.tokens + usage.tokens,
        "cost_usd": state.cost_usd + (usage.cost_usd or 0.0),
        "agent_seconds": state.agent_seconds + usage.seconds,
        "rounds": state.rounds + (state.phase is Phase.FIX),
        "phase": Phase.VERIFY,
        "message": turn.message[-1500:] or None,
    }
    if turn.error:
        update |= {"status": Status.FAILED, "note": f"{agent.name} failed: {turn.error}"}
    return state.model_copy(update=update)


def _baseline(state: RunState, bundle: Bundle) -> RunState:
    """Whether the checks that fail now failed at the base commit too, so such a check is
    reported as already red instead of looking like the agent's doing. Only failing checks
    are run there, once each, in a temporary worktree of the base (ADR 0024): a run whose
    checks pass pays nothing for the baseline."""
    pending = {
        f.id: f.command
        for f in bundle.checks
        if f.verdict is Verdict.REFUTED and f.command and f.id not in state.baselined
    }
    if not pending:
        return state
    repo = scan(Path(state.worktree))
    failed = failing_at(repo, state.base, sorted(set(pending.values()))) or []
    return state.model_copy(
        update={
            "preexisting": [*state.preexisting, *(i for i, c in pending.items() if c in failed)],
            "baselined": [*state.baselined, *pending],
        }
    )


def level_for(spec: TaskSpec, chosen: VerifyLevel | None) -> VerifyLevel:
    """The verification level of a run: the one the user chose, otherwise deep for high-risk
    specs (the model review runs) and standard for the rest. Fast is never picked for the user:
    it gathers less evidence (ADR 0024)."""
    if chosen is not None:
        return chosen
    return VerifyLevel.DEEP if spec.risk is Risk.HIGH else VerifyLevel.STANDARD


def _verify(state: RunState, spec: TaskSpec, reviewer: Backend | None) -> RunState:
    level = level_for(spec, state.limits.level)
    bundle = verify(spec, state.compile_id, scan(Path(state.worktree)), level=level)
    state = _baseline(state, bundle)
    evidence_id = store.save_evidence(
        Path(state.repo), state.compile_id, bundle.refuted, bundle.model_dump_json()
    )
    tree = snapshot(state)
    update: dict[str, object] = {
        "bundle": bundle,
        "verified_tree": tree,
        "evidence_ids": [*state.evidence_ids, evidence_id],
    }
    refuted = {f.id for f in (*bundle.criteria, *bundle.checks) if f.verdict is Verdict.REFUTED}
    if refuted and (stalled := _no_progress(state, bundle, tree)):
        # Another turn costs a full agent turn and is unlikely to do better than the last one.
        return state.model_copy(update=update | {"status": Status.REFUTED, "note": stalled})
    if refuted and refuted <= set(state.preexisting) and spec.kind is not Kind.BUGFIX:
        # A fix turn costs a full agent turn (ADR 0010). Checks that were red before the run are
        # not this task's to fix unless it is a bugfix, so none is spent on them.
        listed = ", ".join(sorted(refuted))
        update["note"] = f"only checks that failed before the run still fail ({listed})"
    elif refuted:
        if state.rounds >= state.limits.max_rounds:
            return state.model_copy(update=update | {"status": Status.REFUTED})
        return state.model_copy(
            update=update | {"phase": Phase.FIX, "feedback": fix_prompt(bundle, state.preexisting)}
        )
    reviewable = level is VerifyLevel.DEEP and reviewer is not None and not state.reviewed
    if reviewable and bundle.changed_files:
        return state.model_copy(update=update | {"phase": Phase.REVIEW})
    return state.model_copy(update=update | {"phase": Phase.FINISH})


# What differs between two runs of the same failing check: timings, addresses, and paths under
# the temporary directory, which the check sandbox makes fresh for every check.
_NOISE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds)\b|0x[0-9a-fA-F]+|(?:/private)?/(?:var/folders|tmp)/\S*"
)


def _failures(bundle: Bundle) -> set[tuple[str, str]]:
    """Each refuted finding with its command's output, timings and addresses removed."""
    tails = {r.command: _NOISE.sub("", r.tail) for r in bundle.runs}
    return {
        (f.id, tails.get(f.command or "", f.reason))
        for f in (*bundle.criteria, *bundle.checks)
        if f.verdict is Verdict.REFUTED
    }


def _no_progress(state: RunState, bundle: Bundle, tree: str) -> str | None:
    """Why the fix turn just taken made no progress, if it made none: it left the tree as the
    last verification saw it, or the same checks fail with the same output."""
    if state.rounds == 0 or state.bundle is None:
        return None
    if tree == state.verified_tree:
        return "the fix turn changed nothing; another turn is unlikely to help"
    if _failures(bundle) == _failures(state.bundle):
        return "the fix turn left the same checks failing with the same output; another turn is unlikely to help"
    return None


def fix_prompt(bundle: Bundle, preexisting: Sequence[str] = ()) -> str:
    """Only what failed, with the end of its output: the agent already has the spec."""
    tails = {r.command: r.tail for r in bundle.runs}
    lines = ["JAMNIK re-ran the checks after your change. These failed:"]
    for f in (*bundle.criteria, *bundle.checks):
        if f.verdict is Verdict.REFUTED:
            before = (
                " It also failed before your change; fix it only if the task is about it."
                if f.id in preexisting
                else ""
            )
            lines.append(f"\n{f.id}: {f.statement} ({f.reason}){before}")
            if f.command and tails.get(f.command):
                lines.append(f"```\n{tails[f.command]}\n```")
    lines.append(
        "\nFix the cause within the original task's scope. Reply in a few lines; "
        "the checks are re-run independently."
    )
    return "\n".join(lines)


def _review(state: RunState, spec: TaskSpec, reviewer: Backend | None) -> RunState:
    assert reviewer is not None
    diff = _diff(state)
    prompt = review_prompt(spec, diff, trust.origin(Path(state.worktree)))
    try:
        data, usage = reviewer.complete(
            REVIEW_SYSTEM, prompt, strict_schema(Review.model_json_schema())
        )
        store.record_call(
            Path(state.repo),
            "review",
            reviewer.name,
            reviewer.model,
            reviewer.reasoning_effort,
            usage,
            run_id=state.id,
            compile_id=state.compile_id,
        )
        review = Review.model_validate(data)
    except (BackendError, ValueError) as e:
        note = f"review failed, change left unreviewed: {e}"[:800]
        return state.model_copy(update={"phase": Phase.FINISH, "reviewed": True, "note": note})
    update: dict[str, object] = {
        "review": review,
        "reviewed": True,
        "tokens": state.tokens + usage.tokens,
        "cost_usd": state.cost_usd + (usage.cost_usd or 0.0),
    }
    # Findings go to the user, not back to the agent: in the 2026-12-22 measurement the review
    # flagged 2 of 4 correct changes, and a fix turn on a false alarm degrades correct code
    # (ADR 0022). The checks' verdict stands; the findings are risks for the user to weigh.
    return state.model_copy(update=update | {"phase": Phase.FINISH})


def _stage(state: RunState, *flags: str) -> None:
    """Stage what the agent changed, minus secret-looking files and dependency or build
    directories, so an `.env` or `.venv` the run created never reaches a reviewer or a commit."""
    if paths := scan(Path(state.worktree)).dirty():
        git(state.worktree, "add", "-A", *flags, "--", *paths)


def _diff(state: RunState) -> str:
    _stage(state, "-N")
    text = git(state.worktree, "diff", state.base)
    return text if len(text) <= DIFF_CHARS else text[:DIFF_CHARS] + "\n... diff truncated"


def peek(state: RunState, limit: int = 400_000) -> tuple[str, bool]:
    """The run's change against its base, committed or not, without touching the index, so it
    is safe while the agent works. New files are included; secret-looking files and dependency
    or build directories are left out, as when staging. Returns the diff and whether it was cut."""
    wt = state.worktree

    def keep(path: str) -> bool:
        return not SECRET.search(path) and not set(Path(path).parts) & SKIP_DIRS

    tracked = [p for p in git(wt, "diff", "--name-only", state.base).splitlines() if keep(p)]
    parts = [git(wt, "diff", state.base, "--", *tracked)] if tracked else []
    for path in git(wt, "ls-files", "--others", "--exclude-standard").splitlines():
        if keep(path):
            new = subprocess.run(  # exits 1 when the files differ, which they always do
                git_argv("diff", "--no-index", "--", "/dev/null", path),
                cwd=wt,
                capture_output=True,
                text=True,
                check=False,
            )
            parts.append(new.stdout.strip())
    text = "\n".join(p for p in parts if p)
    return text[:limit], len(text) > limit


def snapshot(state: RunState) -> str:
    """The git tree of what the run would commit, computed in a throwaway index so the real one
    is untouched. Equal snapshots mean equal content, whatever HEAD is."""
    with tempfile.TemporaryDirectory(prefix="jamnik-index-") as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}

        def run(*args: str) -> str:
            return subprocess.run(
                git_argv(*args),
                cwd=state.worktree,
                env=env,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()

        run("read-tree", "HEAD")
        if paths := scan(Path(state.worktree)).dirty():
            run("add", "-A", "--", *paths)
        return run("write-tree")


def unverified(state: RunState) -> bool:
    """Whether the worktree no longer holds what the last verification saw. A process a check
    left running (one that escaped its process group) could otherwise change the code between
    the verdict and the commit, or between the commit and `take`."""
    return state.verified_tree is not None and snapshot(state) != state.verified_tree


def _finish(state: RunState, spec: TaskSpec) -> RunState:
    """Commit the agent's work to the run's branch and settle the status from the evidence."""
    if unverified(state):
        return state.model_copy(
            update={
                "phase": Phase.DONE,
                "status": Status.FAILED,
                "note": "the worktree changed after verification; JAMNIK commits only what it "
                "verified. Drop this run.",
            }
        )
    _stage(state)
    changed = git(state.worktree, "diff", "--cached", "--name-only", state.base).splitlines()
    commit = None
    note = state.note
    if git(state.worktree, "diff", "--cached", "--name-only"):
        title = spec.raw.splitlines()[0][:60] if spec.raw else "task"
        try:
            git(state.worktree, "commit", "-q", "-m", f"jamnik run {state.id}: {title}")
            commit = git(state.worktree, "rev-parse", "HEAD")
        except subprocess.CalledProcessError as e:
            # Commonly no git identity. The verdict does not depend on the commit, and JAMNIK
            # does not invent an author: the work stays staged for the user to commit.
            reason = (e.stderr or "").strip().splitlines()[-1:] or ["git commit failed"]
            note = f"the work is staged but not committed: {reason[0]}"
    findings = (*state.bundle.criteria, *state.bundle.checks) if state.bundle else ()
    status = Status.INCONCLUSIVE
    if not changed and not policy.is_read_only(spec.kind):
        note = "the agent changed no file"
    elif state.bundle and state.bundle.refuted:
        status = Status.INCONCLUSIVE
    elif undecided := [
        c
        for c in (state.bundle.checks if state.bundle else ())
        if c.verdict is not Verdict.CONFIRMED
    ]:
        # The Definition of Done needs the repository's checks to pass. One that could not
        # decide (timed out, blocked by the sandbox) leaves the run unproven, not verified.
        status = Status.INCONCLUSIVE
        reasons = "; ".join(f"{c.id}: {c.reason}" for c in undecided[:3])
        note = note or f"not every repository check could decide ({reasons})"
    elif any(f.verdict is Verdict.CONFIRMED for f in findings):
        status = Status.VERIFIED
    return state.model_copy(
        update={"phase": Phase.DONE, "status": status, "commit": commit, "note": note}
    )


class TakeRefused(Exception):
    """The run's change cannot go into the user's tree; the run is left as it was."""


def take(state: RunState) -> tuple[RunState, list[str]]:
    """Apply a finished run's change to the user's working tree, uncommitted, then drop the run.

    The change is applied as a patch, not merged, so it works when HEAD has moved, when the run
    could not commit, and without adding the run's commit to the user's history."""
    if state.closed:
        raise TakeRefused(f"run #{state.id} was already {state.closed}")
    if state.phase is not Phase.DONE:
        raise TakeRefused(f"run #{state.id} has not finished; resume it or drop it")
    with claimed(state.id):
        return _take(state)


def _take(state: RunState) -> tuple[RunState, list[str]]:
    if unverified(state):
        raise TakeRefused(
            f"run #{state.id}'s worktree changed after it was verified; drop it instead"
        )
    _stage(state)
    patch = git(state.worktree, "diff", "--cached", "--binary", state.base) + "\n"
    files = git(state.worktree, "diff", "--cached", "--name-only", state.base).splitlines()
    if files:
        # `git apply` changes nothing unless every hunk applies.
        applied = subprocess.run(
            git_argv("apply", "-"),
            cwd=state.repo,
            input=patch,
            capture_output=True,
            text=True,
            check=False,
        )
        if applied.returncode:
            raise TakeRefused(f"the change does not apply to your tree:\n{applied.stderr.strip()}")
    return _close(state, Closed.TAKEN), files


def drop(state: RunState) -> RunState:
    """Remove the run's worktree and branch. Dropping a dropped run changes nothing."""
    if state.closed:
        return state
    with claimed(state.id):
        return _close(state, Closed.DROPPED)


def _close(state: RunState, how: Closed) -> RunState:
    if Path(state.worktree).exists():
        git(state.repo, "worktree", "remove", "--force", state.worktree)
    git(state.repo, "worktree", "prune")
    if git(state.repo, "branch", "--list", state.branch):
        git(state.repo, "branch", "-D", state.branch)
    closed = state.model_copy(update={"closed": how})
    save(closed)
    return closed
