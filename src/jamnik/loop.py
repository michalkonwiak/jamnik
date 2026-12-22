"""The headless loop: execute a spec in a worktree, verify, fix what failed, review if risky.

    compile -> worktree -> execute -> verify --refuted--> fix (same session) -> verify ...
                                         \\--passed, high risk--> review (findings to the user)
                                          \\--passed--> commit to the run's branch

That is the path of a change. Other work takes a shorter one (ADR 0029): a question, an
investigation, a plan, or a review is one agent turn in the user's own checkout, without a
worktree, a branch, or checks, and its result is the reply; `verify` runs the repository's checks
there and calls no model. A run is isolated only when it may edit.

The orchestrator owns proof. The agent edits; `verify` decides from exit codes, and only a
refuted check or a high-risk task costs another model turn. Every phase ends in a checkpoint,
so `resume` continues a run after a crash from the last finished phase. A phase that was cut
off mid-call runs again and sees the worktree as the interrupted call left it.
"""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
import threading
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path

from pydantic import Field

from jamnik import guard, policy, store, tree, trust
from jamnik.agents import AGENTS, Agent, Limit, Turn, command_prefixes
from jamnik.backends import Backend, BackendError, LimitName, Live, Source, Step, Usage
from jamnik.budget import START
from jamnik.compiler import EDITING, strict_schema
from jamnik.config import Choice
from jamnik.intent import READ_ONLY
from jamnik.ir import Assumption, Help, Kind, Mode, Model, Risk, TaskSpec
from jamnik.render import Target, render
from jamnik.repo import SECRET, SKIP_DIRS, Repo, git_argv, scan
from jamnik.trace import Tracer
from jamnik.tree import Tree, TreeKind, copy_packages, git, names, packages, raw
from jamnik.verify import Bundle, Verdict, VerifyLevel, failing_at, verify

TARGETS = {"codex": Target.CODEX, "claude": Target.CLAUDE}
DIFF_CHARS = 20_000
MESSAGE_CHARS = 60_000
STEPS_KEPT = 300
ACTIONS_KEPT = 1_000
STOPPED: dict[LimitName, str] = {
    "tokens": "the run's own budget stopped the agent before it finished",
    "usd": "the run's own cost limit stopped the agent before it finished",
    "context": "the conversation reached the size limit set for this run",
}
PROGRESS_EVERY_S = 1.0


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
    ANSWERED = "answered"  # a read-only run that has its reply
    CHANGED = "changed"  # the agent changed files, and nothing checked them (`Help.DIRECT`)
    NO_CHANGE = "no_change"  # the agent finished and left every file as it was
    VERIFIED = "verified"
    REFUTED = "refuted"
    INCONCLUSIVE = "inconclusive"
    OVER_BUDGET = "over_budget"
    FAILED = "failed"


class Limits(Model):
    max_rounds: int = 2
    max_tokens: int = 2_000_000
    max_usd: float | None = None
    max_context: int | None = None
    basis: list[str] = Field(
        default_factory=list[str], description="Where the token budget comes from"
    )
    # How much evidence verification gathers; None picks it from the spec's risk (`level_for`).
    level: VerifyLevel | None = None


class Closed(StrEnum):
    """What the user did with a finished run. A closed run has no worktree or branch."""

    TAKEN = "taken"
    DROPPED = "dropped"
    EMPTY = "empty"  # JAMNIK removed the worktree itself: nothing in it differed from the base


class ReviewFinding(Model):
    file: str
    problem: str


class Review(Model):
    approve: bool
    findings: list[ReviewFinding]


class Exchange(Model):
    question: str
    answer: str | None = None


class BuiltOn(Model):
    """The earlier run a new one goes on from: an answer, or a change the user took or dropped."""

    run_id: int
    question: str
    answer: str
    session: str | None = Field(
        description="The conversation the change goes on from; null: it gets the answer's text"
    )
    changed: list[str] = Field(
        default_factory=list[str], description="Files that are not as they were for that answer"
    )
    change: Closed | None = Field(
        default=None, description="What became of the earlier run's change; null: it made none"
    )


class RunState(Model):
    id: int
    repo: str
    compile_id: int
    agent: str
    # What JAMNIK asked for. `models` is what the CLI said it used; empty when it does not say.
    model: str | None
    effort: str | None = None
    models: list[str] = Field(default_factory=list[str])
    protection: guard.Protection | None = Field(
        default=None, description="What kept the agent away from secrets; null: not recorded"
    )
    # Who does the deep level's review. None: the agent's own provider and model.
    reviewer: Choice | None = None
    user_tools: bool = False
    mode: Mode = Mode.IMPLEMENT
    help: Help = Help.SPEC
    images: list[str] = Field(
        default_factory=list[str], description="Pictures that go with the next message"
    )
    tree: Tree | None = Field(default=None, description="The code it works on; null: not recorded")
    # When the user's uncommitted files were last written, as the agent read them in place.
    stamps: dict[str, tuple[int, int]] = Field(default_factory=dict[str, tuple[int, int]])
    basis: BuiltOn | None = None
    # Where the agent works: a worktree JAMNIK made, or the user's own checkout, which JAMNIK
    # never stages, commits, resets, or removes. Only a run that may edit has a branch.
    worktree: str
    branch: str
    base: str
    limits: Limits
    phase: Phase = Phase.EXECUTE
    stopped_by: LimitName | None = Field(
        default=None, description="Which of the run's limits stopped it"
    )
    status: Status = Status.RUNNING
    since: float | None = Field(
        default=None, description="When the work under way began; the last such time once it ended"
    )
    session: str | None = None
    # The CLI's last report that covered the whole session, to tell a resumed turn's share.
    session_usage: Usage | None = None
    rounds: int = 0
    reviewed: bool = False
    tokens: int = 0
    cost_usd: float = 0.0
    # What was spent before the user let the run go on: each stretch has the whole budget.
    budgeted_tokens: int = 0
    budgeted_usd: float = 0.0
    agent_seconds: float = 0.0
    bundle: Bundle | None = None
    verified_tree: str | None = None
    review: Review | None = None
    feedback: str | None = None
    commit: str | None = None
    files: list[str] = Field(
        default_factory=list[str], description="What the finished change touches"
    )
    # How the run stood before a further message, for when that message changes no file.
    stood: Status | None = None
    message: str | None = None
    # What the agent was asked and answered, further messages included.
    exchanges: list[Exchange] = Field(default_factory=list[Exchange])
    # The next message to the session, when the user wrote one.
    reply: str | None = None
    # Each model call the CLI showed, oldest first, and the turn in progress.
    steps: list[Step] = Field(default_factory=list[Step])
    live: Live | None = None
    actions: list[Source] = Field(
        default_factory=list[Source], description="What the agent did, oldest first"
    )
    note: str | None = None
    evidence_ids: list[int] = Field(default_factory=list[int])
    preexisting: list[str] = Field(default_factory=list[str])
    # Checks already run at the base commit to learn whether they failed before the run.
    baselined: list[str] = Field(default_factory=list[str])
    closed: Closed | None = None

    @property
    def isolated(self) -> bool:
        return bool(self.branch)

    @property
    def owned(self) -> bool:
        """Whether the worktree is JAMNIK's to remove."""
        return self.worktree != self.repo

    @property
    def budget_spent(self) -> int:
        return self.tokens - self.budgeted_tokens


def limits_for(
    mode: Mode,
    max_rounds: int | None = None,
    max_tokens: int | None = None,
    max_usd: float | None = None,
    level: VerifyLevel | None = None,
    max_context: int | None = None,
    basis: Sequence[str] = (),
    help: Help = Help.SPEC,
) -> Limits:
    """What the user set, and for the rest what the mode calls for. Autopilot buys more proof:
    the deep level, with its model review, and more rounds to fix what the checks refute."""
    autopilot = mode is Mode.AUTOPILOT
    if help is not Help.SPEC and not autopilot:
        # One turn for one message. What the checks find is shown, and a fix is the user's call.
        max_rounds, level = 0, level or VerifyLevel.STANDARD
    rounds = max_rounds if max_rounds is not None else (4 if autopilot else 2)
    return Limits(
        max_rounds=rounds,
        max_tokens=max_tokens or START[mode],
        max_usd=max_usd,
        max_context=max_context,
        basis=list(basis),
        level=level or (VerifyLevel.DEEP if autopilot else None),
    )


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


def worktree_root() -> Path:
    return store.db_path().parent / "worktrees"


CLAIM_TRIES = 10


class RunBusy(Exception):
    """Another live process is driving this run."""


def lock_path(run_id: int) -> Path:
    return store.db_path().parent / "locks" / f"run-{run_id}.pid"


def holder(run_id: int) -> int | None:
    """The live process driving this run, or None when nobody is (never started, finished, or
    the process died: an interrupted run). The kernel's lock on the file decides, not the number
    in it: after a restart of the machine that number can belong to any program."""
    try:
        with lock_path(run_id).open() as f:
            try:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                for _ in range(100):  # locked, and its number about to be written
                    if pid := f.read():
                        return int(pid)
                    time.sleep(0.001)
    except (OSError, ValueError):
        return None
    return None


def _lock(path: Path) -> int | None:
    """An open file with this process's lock on it, or None when another process has it."""
    for _ in range(CLAIM_TRIES):
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # The last driver removes the file as it leaves; a lock on a removed file is no lock.
            if path.exists() and os.path.samestat(os.fstat(fd), path.stat()):
                return fd
        except BlockingIOError:
            time.sleep(0.02)  # `holder` in another process takes the lock for an instant
        except FileNotFoundError:
            pass
        os.close(fd)
    return None


@contextmanager
def claimed(run_id: int) -> Generator[None]:
    """Hold the run's lock while driving it, so two processes never drive one worktree. The lock
    goes away with the process that holds it, however it ends."""
    path = lock_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    if (fd := _lock(path)) is None:
        who = f"process {pid}" if (pid := holder(run_id)) else "another process"
        raise RunBusy(f"run #{run_id} is in progress in {who}")
    try:
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        path.unlink(missing_ok=True)
        os.close(fd)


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
    ref: str | None = None,
    basis: RunState | None = None,
    carry: bool = True,
    help: Help = Help.SPEC,
    images: Sequence[str] = (),
) -> RunState:
    """Reserve a run and checkpoint it. A run that may edit gets a worktree on a new branch, with
    a copy of the user's uncommitted work; any other works in the checkout as it is. With `ref`
    both get a worktree of that branch or commit instead (ADR 0032).

    `basis` is an earlier answer this change carries out. With `carry` its conversation goes on,
    where the agent can do that and it is not too long; otherwise the change gets its text."""
    isolated = spec.mode in EDITING
    if isolated and not repo.is_git:
        raise ValueError("a headless run needs a git repository with at least one commit")
    trust.require(repo.root)
    works_on = tree.preview(repo, ref, isolated)
    base = tree.held_by(repo, works_on) if isolated or ref is not None else ""
    built = _basis(basis, agent_name, user_tools, carry) if basis else None
    if basis and built:
        built = built.model_copy(update={"changed": _moved(basis, repo, works_on)})
    run_id = store.new_run(repo.root)
    branch, path = "", repo.root
    if base:
        try:
            free, path = _free(repo, run_id)
            branch = free if isolated else ""
            path.parent.mkdir(parents=True, exist_ok=True)
            on = ("-b", branch) if branch else ("--detach",)
            git(repo.root, "worktree", "add", "-q", *on, str(path), base)
            _refuse_untrusted(repo, path, branch)
            brought = copy_packages(repo.root, path)
            absent = [p for p in packages(repo.root) if p not in brought]
            works_on = works_on.model_copy(
                update={"packages": brought, "ignored": [*works_on.ignored, *absent]}
            )
        except BaseException:
            store.forget_run(run_id)
            raise
    state = RunState(
        id=run_id,
        repo=str(repo.root),
        compile_id=compile_id,
        mode=spec.mode,
        help=help,
        images=list(images),
        agent=agent_name,
        model=model,
        effort=effort,
        reviewer=reviewer,
        user_tools=user_tools,
        protection=guard.protection(agent_name, user_tools) if agent_name else None,
        tree=works_on,
        stamps=_stamps(repo) if works_on.kind is TreeKind.LIVE else {},
        basis=built,
        session_usage=basis.session_usage if basis and built and built.session else None,
        worktree=str(path),
        branch=branch,
        base=base,
        limits=limits,
        phase=Phase.VERIFY if spec.mode is Mode.VERIFY else Phase.EXECUTE,
        exchanges=[] if spec.mode is Mode.VERIFY else [Exchange(question=spec.raw)],
    )
    save(state)
    return state


def _refuse_untrusted(repo: Repo, path: Path, branch: str) -> None:
    """Another commit can carry agent configuration the user never trusted."""
    try:
        trust.require(path)
    except trust.Untrusted:
        git(repo.root, "worktree", "remove", "--force", str(path))
        if branch:
            git(repo.root, "branch", "-D", branch)
        raise


# A conversation is read again by every later model call. Past this estimate its answer alone is
# the better start. Judgment, not a measurement.
CARRY_TOKENS = 100_000
CHARS_PER_TOKEN = 4
# What an agent CLI's own instructions and tools take before it reads anything, about.
AGENT_START = 15_000


def conversation(state: RunState) -> int:
    """About how many tokens the run's conversation holds: as reported, else by its size."""
    if state.steps:
        return state.steps[-1].context
    said = sum(len(x.answer or "") + len(x.question) for x in state.exchanges)
    return AGENT_START + (sum(a.chars for a in state.actions) + said) // CHARS_PER_TOKEN


def _basis(earlier: RunState, agent_name: str, user_tools: bool, carry: bool) -> BuiltOn:
    last = next((x for x in reversed(earlier.exchanges) if x.answer), None)
    if last is None and earlier.message:  # a change recorded before changes kept what was said
        last = Exchange(question="", answer=earlier.message)
    if last is None:
        raise ValueError(f"run #{earlier.id} has no answer to build on")
    goes_on = (
        carry
        and earlier.agent == agent_name
        and AGENTS[agent_name].can_fork
        and earlier.user_tools == user_tools
        and conversation(earlier) <= CARRY_TOKENS
    )
    return BuiltOn(
        run_id=earlier.id,
        question=last.question,
        answer=last.answer or "",
        session=earlier.session if goes_on else None,
        change=earlier.closed or Closed.DROPPED if earlier.isolated else None,
    )


def _moved(earlier: RunState, repo: Repo, now: Tree) -> list[str]:
    """What differs between the code an answer is about and the code its change starts from."""
    then = earlier.tree
    if then is None or not then.commit or not now.commit:
        return []
    paths: set[str] = set()
    if then.commit != now.commit:
        paths |= set(
            names(repo.root, "diff", "--name-only", "--no-renames", then.commit, now.commit)
        )
    return sorted(
        paths | _differing(earlier.stamps, {} if now.kind is TreeKind.COMMIT else _stamps(repo))
    )


def _free(repo: Repo, run_id: int) -> tuple[str, Path]:
    """A branch and a directory nobody has. Ids restart with a new store, and the repository
    remembers the branches of the old one."""
    for n in range(1, 1000):
        name = f"run-{run_id}" if n == 1 else f"run-{run_id}-{n}"
        path = worktree_root() / f"{repo.root.name}-{name.removeprefix('run-')}"
        if not path.exists() and not git(repo.root, "branch", "--list", f"jamnik/{name}"):
            return f"jamnik/{name}", path
    raise ValueError(f"every branch name for run {run_id} is taken; delete old jamnik/ branches")


class ReplyRefused(Exception):
    """The run has nothing to continue; it is left as it was."""


CONTINUE = "Continue where you stopped."
FIX_ASKED = "Fix what the checks found."


def reply(
    state: RunState,
    text: str | None = None,
    mode: Mode | None = None,
    limits: Limits | None = None,
    images: Sequence[str] = (),
) -> RunState:
    """Set a run up for another turn in the same session: a further message, or more room for a
    run its budget stopped. Either gets the run's whole budget again, or `limits`. The agent of a
    change goes on in the change's own copy; without `text` it gets what the checks refuted. A
    follow-up to an answer may ask in another read-only `mode`; turning an answer into a change
    starts a run of its own. The caller then drives it."""
    if state.closed:
        raise ReplyRefused(f"run #{state.id} was {state.closed}")
    if state.status is Status.RUNNING:
        raise ReplyRefused(f"run #{state.id} is still working")
    refuted = state.bundle is not None and state.bundle.refuted
    if state.isolated and state.status is not Status.OVER_BUDGET and not (text or refuted):
        raise ReplyRefused("say what the agent should do next")
    if not state.session or state.mode is Mode.VERIFY:
        raise ReplyRefused(f"run #{state.id} has no agent session to continue")
    if mode is not None and (state.isolated or mode not in READ_ONLY):
        raise ReplyRefused("a follow-up can only ask, investigate, plan, or review")
    held = (limits or state.limits).max_context
    if state.stopped_by == "context" and held and held <= (state.limits.max_context or 0):
        raise ReplyRefused("the conversation is at its limit; allow a larger one to go on")
    update: dict[str, object] = {
        "status": Status.RUNNING,
        "note": None,
        "stopped_by": None,
        "limits": limits or state.limits,
        "budgeted_tokens": state.tokens,
        "budgeted_usd": state.cost_usd,
        "images": list(images),
    }
    if not state.isolated:
        asked = text or CONTINUE
        changed = mode is not None and mode is not state.mode
        update |= {
            "mode": mode or state.mode,
            "phase": Phase.EXECUTE,
            "reply": _in_mode(mode, asked) if mode and changed else asked,
            "exchanges": [*state.exchanges, Exchange(question=asked)],
        }
        if not state.owned:  # the user may have worked on it since the last answer
            repo = scan(Path(state.repo))
            update |= {"tree": tree.preview(repo, None, edits=False), "stamps": _stamps(repo)}
    elif state.status is Status.OVER_BUDGET:
        if state.phase is Phase.EXECUTE:  # a fix turn has its feedback waiting
            update["reply"] = text or CONTINUE
    else:
        fix = fix_prompt(state.bundle) if state.bundle and not text else None
        update |= {
            "phase": Phase.EXECUTE,
            "reply": text or fix,
            "exchanges": [*state.exchanges, Exchange(question=text or FIX_ASKED)],
            "stood": state.status,
            "rounds": 0,
            "reviewed": False,
        }
        _uncommit(state)
    continued = state.model_copy(update=update)
    save(continued)
    return continued


def _in_mode(mode: Mode, text: str) -> str:
    return "\n".join([text, "", "For this reply:", *(f"- {x}" for x in policy.contract(mode))])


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
        state = state.model_copy(update={"since": time.time()})
        save(state)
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
    if state.reply:
        return state.reply
    if state.phase is Phase.EXECUTE and state.session:
        return CONTINUE  # the first turn was cut off; its session has the task
    if state.mode in READ_ONLY or state.help is not Help.SPEC:
        task = render(spec, TARGETS[state.agent], help=state.help)
        return f"{task}\n\n{_built_on(state.basis, state.mode)}" if state.basis else task
    unattended = policy.workflow(spec.kind, spec.risk, unattended=True)
    if state.mode is Mode.AUTOPILOT:
        unattended = (*unattended, policy.AUTOPILOT_STEP)
    task = render(
        spec.model_copy(
            update={"workflow": unattended, "questions": (), "assumptions": _decide(spec)}
        ),
        TARGETS[state.agent],
    )
    if state.phase is Phase.EXECUTE:
        return f"{task}\n\n{_built_on(state.basis, state.mode)}" if state.basis else task
    if state.session:
        return state.feedback or ""
    return f"{task}\n\n{state.feedback or ''}"


BASIS_CHARS = 16_000


def _built_on(basis: BuiltOn, mode: Mode) -> str:
    since = ""
    if basis.changed:
        named = ", ".join(basis.changed[:20]) + (" and more" if len(basis.changed) > 20 else "")
        since = f"\n\nThese files changed since that answer; read them again: {named}"
    return _basis_text(basis, mode) + since


_NOW = {
    Closed.TAKEN: "The user took your change into the project.",
    Closed.DROPPED: "The user did not take your change, so the project is without it.",
    Closed.EMPTY: "You changed nothing then.",
}


def _basis_text(basis: BuiltOn, mode: Mode) -> str:
    edits = mode in EDITING
    where = (
        "The working directory is now a separate copy of the project, in which you can edit; use "
        "paths relative to it."
        if edits
        else "The working directory is now the project itself. Change no files."
    )
    if basis.change:
        went = _NOW[basis.change]
        if basis.session:
            return f"This goes on from this conversation. {went} {where}"
        return f"This goes on from earlier work. {went}\n\n{_earlier(basis)}"
    if basis.session and not edits:
        return f"This goes on from this conversation. {where}"
    if basis.session:
        return (
            "This change carries out your last answer in this conversation. Rely on what you "
            f"already read instead of exploring again. {where}"
        )
    return (
        "This change carries out an earlier analysis. Start from the places it names and check "
        if edits
        else "This goes on from an earlier answer. Start from the places it names and check "
    ) + f"them against the code; do not repeat the exploration.\n\n{_earlier(basis)}"


def _earlier(basis: BuiltOn) -> str:
    answer = basis.answer
    if len(answer) > BASIS_CHARS:
        answer = answer[:BASIS_CHARS] + "\n[cut]"
    return f"<analysis>\nAsked: {basis.question}\n\n{answer}\n</analysis>"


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
    return state.budget_spent >= cap.max_tokens or (
        cap.max_usd is not None and state.cost_usd - state.budgeted_usd >= cap.max_usd
    )


class _Progress:
    """Checkpoints the turn in progress now and then, so a front end can show it. What comes in
    between two checkpoints is saved by a timer: an agent can go quiet for minutes afterwards."""

    def __init__(self, state: RunState) -> None:
        self._state = state
        self._last = -PROGRESS_EVERY_S
        self._waiting: threading.Timer | None = None
        self._over = False
        self._lock = threading.Lock()

    def __call__(self, live: Live) -> None:
        with self._lock:
            if self._waiting:
                self._waiting.cancel()
            wait = self._last + PROGRESS_EVERY_S - time.monotonic()
            if wait <= 0:
                self._save(live)
                return
            self._waiting = threading.Timer(wait, self._late, [live])
            self._waiting.daemon = True
            self._waiting.start()

    def _late(self, live: Live) -> None:
        with self._lock:
            if not self._over:
                self._save(live)

    def _save(self, live: Live) -> None:
        self._last = time.monotonic()
        # With the session on record, a turn that is cut off goes on where it was.
        session = live.session or self._state.session
        save(self._state.model_copy(update={"live": live, "session": session}))

    def __enter__(self) -> _Progress:
        return self

    def __exit__(self, *_: object) -> None:
        """Nothing is saved after this, so a late checkpoint never replaces the turn's result."""
        with self._lock:
            self._over = True
            if self._waiting:
                self._waiting.cancel()


def _limit(state: RunState, progress: _Progress) -> Limit:
    cap = state.limits
    return Limit(
        tokens=cap.max_tokens - state.budget_spent,
        usd=None if cap.max_usd is None else cap.max_usd - state.cost_usd + state.budgeted_usd,
        context=cap.max_context,
        progress=progress,
    )


def _agent_turn(state: RunState, agent: Agent, prompt: str, spec: TaskSpec) -> RunState:
    if _over_budget(state):
        return state.model_copy(
            update={"status": Status.OVER_BUDGET, "note": STOPPED["tokens"], "stopped_by": "tokens"}
        )
    repo = scan(Path(state.worktree))
    # A question needs no command of the repository run; looking into one may.
    runs_checks = state.isolated or state.mode is Mode.INVESTIGATE
    allowed = command_prefixes(
        [c.command for role in policy.CHECK_ROLES if (c := repo.command(role)) and runs_checks]
    )
    before = {} if state.isolated else _stamps(repo)
    turn: Turn
    agent = agent.showing(tuple(state.images)) if state.images else agent
    forked = state.basis.session if state.basis else None
    with _Progress(state) as progress:
        limit = _limit(state, progress)
        if state.session:
            turn = agent.resume(state.session, prompt, state.worktree, allowed, limit)
        elif forked:
            turn = agent.fork(forked, prompt, state.worktree, allowed, limit)
        else:
            turn = agent.start(prompt, state.worktree, allowed, limit)
    usage = turn.usage
    if turn.session_usage and state.session_usage:
        usage = usage.since(state.session_usage)
    fixing = state.phase is Phase.FIX
    store.record_call(
        Path(state.repo),
        "fix" if fixing else "implement" if state.isolated else "answer",
        agent.name,
        agent.model,
        agent.effort,
        usage,
        ok=not turn.error,
        run_id=state.id,
        compile_id=state.compile_id,
    )
    message = turn.message[:MESSAGE_CHARS].strip() or None
    update: dict[str, object] = {
        "session": turn.session or state.session,
        "session_usage": turn.usage if turn.session_usage else state.session_usage,
        "models": list(dict.fromkeys([*state.models, *usage.models])),
        "tokens": state.tokens + usage.tokens,
        "cost_usd": state.cost_usd + (usage.cost_usd or 0.0),
        "agent_seconds": state.agent_seconds + usage.seconds,
        "steps": [*state.steps, *turn.steps][-STEPS_KEPT:],
        "actions": [*state.actions, *turn.actions][-ACTIONS_KEPT:],
        "live": None,
        "message": message,
    }
    if state.exchanges:
        last = state.exchanges[-1].model_copy(update={"answer": message})
        update["exchanges"] = [*state.exchanges[:-1], last]
    if turn.error:
        update |= {"status": Status.FAILED, "note": f"{agent.name} failed: {turn.error}"}
        return state.model_copy(update=update)
    if turn.stopped:
        # The phase stays, so that `reply` can go on from here.
        update |= {
            "status": Status.OVER_BUDGET,
            "note": STOPPED[turn.stopped],
            "stopped_by": turn.stopped,
            "reply": None,
        }
        return state.model_copy(update=update)
    update |= {"rounds": state.rounds + fixing, "phase": Phase.VERIFY, "reply": None, "images": []}
    done = state.model_copy(update=update)
    if not state.isolated:
        return _answered(done, sorted(_differing(before, _stamps(repo))))
    return _worked(done, fixing)


def _worked(state: RunState, fixing: bool) -> RunState:
    """Where a change goes after an agent turn: to the checks, or straight to its end."""
    if state.stood:
        if not unverified(state):  # the message changed no file, so what is known still holds
            return state.model_copy(
                update={"phase": Phase.DONE, "status": state.stood, "stood": None}
            )
        state = state.model_copy(
            update={"stood": None, "bundle": None, "review": None, "verified_tree": None}
        )
    if state.help is Help.DIRECT and state.mode is not Mode.AUTOPILOT and _changes(state):
        return state.model_copy(update={"phase": Phase.FINISH})
    return _unchanged(state) if not fixing and not _changes(state) else state


def _stamps(repo: Repo) -> dict[str, tuple[int, int]]:
    """When each uncommitted file was last written, and its size."""
    out: dict[str, tuple[int, int]] = {}
    for path in repo.changed() if repo.is_git else []:
        try:
            at = (repo.root / path).stat()
        except OSError:  # a deleted file
            out[path] = (0, 0)
        else:
            out[path] = (at.st_mtime_ns, at.st_size)
    return out


def _differing(before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]) -> set[str]:
    return {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}


def _answered(state: RunState, touched: list[str]) -> RunState:
    """Settle a read-only run: its reply is the result, so only a missing one is a failure."""
    if not state.message:
        return state.model_copy(
            update={"status": Status.FAILED, "note": f"{state.agent} failed: it gave no answer"}
        )
    note = None
    if touched:
        # The agent has no tool to edit with, so this is most likely the user's own work.
        shown = ", ".join(touched[:5]) + (" and more" if len(touched) > 5 else "")
        note = f"these files changed while the agent was reading: {shown}"
    return state.model_copy(update={"phase": Phase.DONE, "status": Status.ANSWERED, "note": note})


def _changes(state: RunState) -> bool:
    return bool(
        git(state.worktree, "diff", "--name-only", state.base) or scan(Path(state.worktree)).dirty()
    )


def _unchanged(state: RunState) -> RunState:
    """The agent finished without a change. There is nothing to check and nothing to take, so the
    reply is all the run has. Its worktree goes too, unless something is left in it."""
    done = state.model_copy(update={"phase": Phase.DONE, "status": Status.NO_CHANGE})
    if git(state.worktree, "status", "--porcelain"):
        return done
    return _close(done, Closed.EMPTY)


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


def _check_tree(state: RunState, spec: TaskSpec) -> RunState:
    """Verify mode: the repository's checks on the user's checkout as it is. No model is called,
    and nothing is changed."""
    level = state.limits.level or VerifyLevel.STANDARD
    bundle = verify(spec, state.compile_id, scan(Path(state.worktree)), level=level)
    evidence_id = store.save_evidence(
        Path(state.repo), state.compile_id, bundle.refuted, bundle.model_dump_json()
    )
    status, note = _settle(bundle)
    if bundle.refuted:
        status = Status.REFUTED
    elif not bundle.checks:
        note = "JAMNIK found no test, lint, or type check command in this project"
    return state.model_copy(
        update={
            "bundle": bundle,
            "evidence_ids": [evidence_id],
            "phase": Phase.DONE,
            "status": status,
            "note": note,
        }
    )


def _verify(state: RunState, spec: TaskSpec, reviewer: Backend | None) -> RunState:
    if not state.isolated:
        return _check_tree(state, spec)
    level = level_for(spec, state.limits.level)
    bundle = verify(spec, state.compile_id, scan(Path(state.worktree)), level=level)
    state = _baseline(state, bundle)
    evidence_id = store.save_evidence(
        Path(state.repo), state.compile_id, bundle.refuted, bundle.model_dump_json()
    )
    tree = snapshot(state)
    update: dict[str, object] = {
        "bundle": bundle,
        "files": list(bundle.changed_files),
        "verified_tree": tree,
        "evidence_ids": [*state.evidence_ids, evidence_id],
    }
    refuted = {f.id for f in (*bundle.criteria, *bundle.checks) if f.verdict is Verdict.REFUTED}
    if refuted and (stalled := _no_progress(state, bundle, tree)):
        # Another turn costs a full agent turn and is unlikely to do better than the last one.
        return state.model_copy(update=update | {"phase": Phase.FINISH, "note": stalled})
    if refuted and _excused(state.model_copy(update={"bundle": bundle}), spec):
        # A fix turn costs a full agent turn (ADR 0010). Checks that were red before the run are
        # not this task's to fix unless it is a bugfix, so none is spent on them.
        listed = ", ".join(sorted(refuted))
        update["note"] = f"only checks that failed before the run still fail ({listed})"
    elif refuted:
        if state.rounds >= state.limits.max_rounds:
            return state.model_copy(update=update | {"phase": Phase.FINISH})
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


STALLED = (
    "the fix turn changed nothing; another turn is unlikely to help",
    "the fix turn left the same checks failing with the same output; another turn is unlikely "
    "to help",
)


def _no_progress(state: RunState, bundle: Bundle, tree: str) -> str | None:
    """Why the fix turn just taken made no progress, if it made none: it left the tree as the
    last verification saw it, or the same checks fail with the same output."""
    if state.rounds == 0 or state.bundle is None:
        return None
    if tree == state.verified_tree:
        return STALLED[0]
    if _failures(bundle) == _failures(state.bundle):
        return STALLED[1]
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
    """Stage what the agent changed, minus new files that look like secrets, dependencies, or
    build output, so an `.env` or `.venv` the run created never reaches a commit."""
    if paths := scan(Path(state.worktree)).dirty(source=True):
        git(state.worktree, "--literal-pathspecs", "add", "-A", *flags, "--", *paths)


def _diff(state: RunState) -> str:
    _stage(state, "-N")
    seen = [p for p in names(state.worktree, "diff", "--name-only", state.base) if _shown(p)]
    text = _patch(state.worktree, state.base, seen)
    return text if len(text) <= DIFF_CHARS else text[:DIFF_CHARS] + "\n... diff truncated"


def _shown(path: str) -> bool:
    return not SECRET.search(path)


def _patch(worktree: str, base: str, paths: list[str]) -> str:
    return git(worktree, "--literal-pathspecs", "diff", base, "--", *paths) if paths else ""


def peek(state: RunState, limit: int = 400_000) -> tuple[str, bool]:
    """The run's change against its base, committed or not, without touching the index, so it
    is safe while the agent works. New files are included; secret-looking files and dependency
    or build directories are left out, as when staging. Returns the diff and whether it was cut."""
    wt = state.worktree
    tracked = [p for p in names(wt, "diff", "--name-only", state.base) if _shown(p)]
    parts = [_patch(wt, state.base, tracked)]
    for path in names(wt, "ls-files", "--others", "--exclude-standard"):
        if _shown(path) and not set(Path(path).parts) & SKIP_DIRS:
            new = subprocess.run(  # exits 1 when the files differ, which they always do
                git_argv("diff", "--no-index", "--", "/dev/null", path),
                cwd=wt,
                capture_output=True,
                check=False,
            )
            parts.append(new.stdout.decode(errors="replace").strip())
    text = "\n".join(p for p in parts if p)
    return text[:limit], len(text) > limit


def snapshot(state: RunState) -> str:
    """The git tree of what the run would commit, computed in a throwaway index so the real one
    is untouched. Equal snapshots mean equal content, whatever HEAD is."""
    return tree.write(state.worktree, scan(Path(state.worktree)).dirty(source=True))


def unverified(state: RunState) -> bool:
    """Whether the worktree no longer holds what the last verification saw. A process a check
    left running (one that escaped its process group) could otherwise change the code between
    the verdict and the commit, or between the commit and `take`."""
    return state.verified_tree is not None and snapshot(state) != state.verified_tree


def _left_behind(state: RunState) -> list[str]:
    """What the agent changed and `_stage` does not take, installed packages aside."""
    here = scan(Path(state.worktree))
    taken = set(here.dirty(source=True))
    rest = (p for p in here.changed() if p not in taken)
    return [p for p in rest if not set(Path(p).parts) & {"node_modules", ".venv", "__pycache__"}]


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
    changed = names(state.worktree, "diff", "--cached", "--name-only", state.base)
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
    if not changed:
        status = Status.NO_CHANGE
    else:
        status, undecided = _settle(state.bundle) if state.bundle else (Status.CHANGED, None)
        if state.bundle and not _excused(state, spec):
            status = Status.REFUTED
        note = note or undecided
        if left := _left_behind(state):
            shown = ", ".join(left[:5]) + (" and more" if len(left) > 5 else "")
            behind = f"not part of the change, by name or place: {shown} in {state.worktree}"
            note = f"{note}; {behind}" if note else behind
    return state.model_copy(
        update={
            "phase": Phase.DONE,
            "status": status,
            "commit": commit or state.commit,
            "note": note,
            "files": list(changed),
            # `take` and a further message compare with it, whether or not checks ran.
            "verified_tree": state.verified_tree or snapshot(state),
        }
    )


def _uncommit(state: RunState) -> None:
    """Take the run's own commit back and keep its work, so what is checked next is again the
    whole change against its base."""
    git(state.worktree, "reset", "-q", "--soft", state.base)


def recheck(state: RunState) -> RunState:
    """Set a finished change up for the repository's checks, with no agent turn after them."""
    if state.closed or not state.isolated or state.phase is not Phase.DONE:
        raise ReplyRefused(f"run #{state.id} has no finished change to check")
    if unverified(state):
        raise ReplyRefused(f"run #{state.id}'s copy changed since the agent finished; drop it")
    update: dict[str, object] = {
        "status": Status.RUNNING,
        "phase": Phase.VERIFY,
        "note": None,
        "rounds": 0,
        "limits": state.limits.model_copy(
            update={"max_rounds": 0, "level": state.limits.level or VerifyLevel.STANDARD}
        ),
    }
    _uncommit(state)
    checked = state.model_copy(update=update)
    save(checked)
    return checked


def _excused(state: RunState, spec: TaskSpec) -> bool:
    """Whether every check that fails did so before the run too, in a task that was not about it."""
    bundle = state.bundle
    refuted = (
        {f.id for f in (*bundle.criteria, *bundle.checks) if f.verdict is Verdict.REFUTED}
        if bundle
        else set[str]()
    )
    return not refuted or (refuted <= set(state.preexisting) and spec.kind is not Kind.BUGFIX)


def _settle(bundle: Bundle) -> tuple[Status, str | None]:
    """What the evidence amounts to, and why when it does not amount to a verdict."""
    if bundle.refuted:
        return Status.INCONCLUSIVE, None
    if undecided := [c for c in bundle.checks if c.verdict is not Verdict.CONFIRMED]:
        # The Definition of Done needs the repository's checks to pass. One that could not
        # decide (timed out, blocked by the sandbox) leaves the run unproven, not verified.
        reasons = "; ".join(f"{c.id}: {c.reason}" for c in undecided[:3])
        return Status.INCONCLUSIVE, f"not every repository check could decide ({reasons})"
    if any(f.verdict is Verdict.CONFIRMED for f in (*bundle.criteria, *bundle.checks)):
        return Status.VERIFIED, None
    return Status.INCONCLUSIVE, None


class TakeRefused(Exception):
    """The run's change cannot go into the user's tree; the run is left as it was."""


def take(state: RunState) -> tuple[RunState, list[str]]:
    """Apply a finished run's change to the user's working tree, uncommitted, then drop the run.

    The change is applied as a patch, not merged, so it works when HEAD has moved, when the run
    could not commit, and without adding the run's commit to the user's history."""
    if state.closed:
        raise TakeRefused(f"run #{state.id} was already {state.closed}")
    if not state.isolated:
        raise TakeRefused(f"run #{state.id} changed nothing, so there is nothing to take")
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
    # As bytes: a file with Windows line ends or in another encoding comes back as it was made.
    patch = raw(state.worktree, "diff", "--cached", "--binary", state.base)
    files = names(state.worktree, "diff", "--cached", "--name-only", state.base)
    if files:
        # `git apply` changes nothing unless every hunk applies.
        applied = subprocess.run(
            git_argv("apply", "-"),
            cwd=state.repo,
            input=patch,
            capture_output=True,
            check=False,
        )
        if applied.returncode:
            said = applied.stderr.decode(errors="replace").strip()
            raise TakeRefused(f"the change does not apply to your tree:\n{said}")
    return _close(state, Closed.TAKEN), files


def drop(state: RunState) -> RunState:
    """Remove the run's worktree and branch. Dropping a dropped run changes nothing."""
    if state.closed:
        return state
    with claimed(state.id):
        return _close(state, Closed.DROPPED)


def _close(state: RunState, how: Closed) -> RunState:
    if not state.owned:  # its "worktree" is the user's checkout
        closed = state.model_copy(update={"closed": how})
        save(closed)
        return closed
    if Path(state.worktree).exists():
        git(state.repo, "worktree", "remove", "--force", state.worktree)
    git(state.repo, "worktree", "prune")
    if state.branch and git(state.repo, "branch", "--list", state.branch):
        git(state.repo, "branch", "-D", state.branch)
    closed = state.model_copy(update={"closed": how})
    save(closed)
    return closed
