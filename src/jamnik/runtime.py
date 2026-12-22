"""The Core protocol: JSON-RPC 2.0 over stdio for the desktop app and other local front ends.

    jamnik serve                 # one JSON object per line on stdin and stdout
    jamnik serve --schema        # JSON Schema of every method and notification
    jamnik serve --typescript    # the same contract as TypeScript (desktop/src/core/protocol.ts)

No network port is opened (ADR 0011). Every method runs the same Core code as the CLI, so a
front end cannot skip a policy the CLI enforces. A headless run executes in a child process
(`jamnik run --resume <id>`) in its own process group: it survives the front end closing, and
`runs.cancel` interrupts it the way Ctrl-C does, keeping the checkpoint. The server watches the
run's checkpoints and sends a `run.event` notification whenever its phase or status changes.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal, TextIO, cast

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from jamnik import (
    attachments,
    budget,
    catalog,
    config,
    core_version,
    doctor,
    editor,
    extensions,
    forge,
    guard,
    insights,
    intent,
    loop,
    memory,
    report,
    store,
    tree,
    trust,
    usage,
    vcs,
)
from jamnik.agents import AGENTS
from jamnik.backends import BackendError, make_backend
from jamnik.compiler import EDITING, compile_task
from jamnik.config import Choice
from jamnik.failures import Failure, classify
from jamnik.ir import Help, Mode, Model, TaskSpec
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import Repo, find_files, scan
from jamnik.report import Report
from jamnik.tree import Tree
from jamnik.trust import TrustLevel
from jamnik.verify import VerifyLevel

PROTOCOL = "2.2"
PARSE_ERROR, INVALID_REQUEST, NO_METHOD, INVALID_PARAMS, INTERNAL = (
    -32700,
    -32600,
    -32601,
    -32602,
    -32603,
)
REFUSED = -32001  # Core understood the request and declined it; the message says why.


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


# Parameters ------------------------------------------------------------------------------


class NoParams(Model):
    pass


class RepoParams(Model):
    repo: str = Field(description="A path inside the repository")


REF = "A branch or commit to work from; null: the files as they are, uncommitted work included"


class CompileParams(RepoParams):
    request: str = Field(min_length=1)
    backend: Literal["offline", "claude", "codex"] | None = Field(
        default=None, description="null: what the settings say for compile"
    )
    model: str | None = None
    effort: str | None = None
    answers: dict[str, str] = Field(
        default_factory=dict[str, str], description="Question text to the user's answer"
    )
    mode: Mode | None = Field(default=None, description="null: read from the request")
    help: Help = Field(
        default=Help.SPEC, description="Only a specification may use a model to compile"
    )
    ref: str | None = Field(default=None, max_length=200, description=REF)
    basis_run: int | None = Field(
        default=None, description="An answered run this request builds on: it says where to look"
    )


HELP = "How much JAMNIK does with the request (ADR 0037)"
IMAGES = "Pictures that go with the message, by their `attachments.add` id"


class RouteParams(Model):
    request: str = Field(max_length=100_000)


class StartParams(RepoParams):
    compile_id: int
    agent: config.ProviderName | None = Field(
        default=None, description="null: what the settings say for implement"
    )
    agent_model: str | None = None
    effort: str | None = None
    reviewer: Choice | None = Field(
        default=None, description="Who reviews at the deep level; null: what the settings say"
    )
    max_rounds: int | None = Field(default=None, ge=0, le=5, description="null: by the mode")
    max_tokens: int | None = Field(default=None, gt=0, description="null: by the mode")
    max_usd: float | None = Field(default=None, gt=0)
    max_context: int | None = Field(default=None, ge=20_000)
    ref: str | None = Field(default=None, max_length=200, description=REF)
    basis_run: int | None = Field(default=None, description="An answered run to build on")
    carry: bool = Field(
        default=True,
        description="Go on from the conversation of `basis_run` where that is possible, rather "
        "than from its answer's text",
    )
    review: bool = True
    user_tools: bool = False
    help: Help = Field(default=Help.SPEC, description=HELP)
    images: list[str] = Field(default_factory=list[str], description=IMAGES)
    level: VerifyLevel | None = Field(
        default=None, description="fast, standard, or deep; default picks by the spec's risk"
    )


class RunParams(RepoParams):
    run_id: int


class ResumeParams(RunParams):
    review: bool = True


class ReplyParams(ResumeParams):
    text: str | None = Field(
        default=None,
        min_length=1,
        max_length=20_000,
        description="A further message; null continues what the budget stopped, or has the agent "
        "fix what the checks refuted",
    )
    images: list[str] = Field(default_factory=list[str], description=IMAGES)
    mode: Mode | None = Field(
        default=None, description="Ask the follow-up in another read-only mode; null: the same"
    )
    max_tokens: int | None = Field(
        default=None, gt=0, description="What this turn may add; null: the run's budget again"
    )
    max_usd: float | None = Field(default=None, gt=0)
    max_context: int | None = Field(default=None, ge=20_000)


class AttachmentParams(Model):
    data: str = Field(max_length=14_000_000, description="The picture, as base64")


class FilesParams(RepoParams):
    query: str = Field(default="", max_length=200)
    limit: int = Field(default=12, ge=1, le=50)


class TreeParams(RepoParams):
    mode: Mode
    ref: str | None = Field(default=None, max_length=200, description=REF)


class BudgetParams(RepoParams):
    mode: Mode
    agent: config.ProviderName
    effort: str | None = None
    compile_id: int | None = Field(default=None, description="Its spec refines the figure")


class SettingsParams(Model):
    repo: str | None = Field(default=None, description="null: the global settings")


class SettingsSetParams(SettingsParams):
    settings: config.ModelSettings


class UsageInsightsParams(Model):
    filter: usage.UsageFilter = Field(default_factory=usage.UsageFilter)


class UsageParams(Model):
    filter: usage.UsageFilter = Field(default_factory=usage.UsageFilter)
    bucket: usage.Bucket = usage.Bucket.DAY


class UsageCallsParams(RepoParams):
    run_id: int | None = None
    compile_id: int | None = None


class UsageExportParams(Model):
    filter: usage.UsageFilter = Field(default_factory=usage.UsageFilter)
    path: str = Field(description="Where the user chose to save: a .csv or .json file")


class RunSearchParams(Model):
    query: str = Field(min_length=1, max_length=200)
    repo: str | None = Field(default=None, description="null: every listed project")
    limit: int = Field(default=30, ge=1, le=100)


class MemoryParams(RepoParams):
    memory_id: int


class MemoryAddParams(RepoParams):
    claim: str = Field(min_length=1, max_length=1000)
    source: str | None = Field(default=None, description="The file the fact rests on")
    user: bool = Field(default=False, description="Applies to every repository")


class MemoryRevertParams(RepoParams):
    event_id: int


# Results ---------------------------------------------------------------------------------


class Initialized(Model):
    protocol: str
    core_version: str
    methods: list[str]
    home: str = Field(description="The user's home directory, for showing paths as ~/...")
    data_dir: str = Field(description="Where JAMNIK keeps its database and worktrees")


class Project(Model):
    root: str
    name: str
    is_git: bool
    branch: str | None
    languages: list[str]
    checks: dict[str, str]
    trust: TrustLevel = Field(description="Whether JAMNIK may run checks and agents here")


class CompileResult(Model):
    compile_id: int
    spec: TaskSpec
    ready: bool = Field(description="No open questions or errors: runs.start accepts it")
    prompt: str
    tokens: int
    tree: Tree = Field(description="The code a run started now would work on")


class Started(Model):
    run_id: int


class RunView(loop.RunState):
    interrupted: bool = Field(description="Running, but no live process is driving it")
    failure: Failure | None = Field(description="Why the agent failed, when it did")
    intent: str | None = Field(description="What the run's spec asks for")
    report: Report | None = Field(
        default=None, description="What verification found, most urgent first (ADR 0023)"
    )
    spend: usage.RunUsage | None = Field(description="null: no model was called")
    reads: str | None = Field(description="What the agent could read; null: not recorded")
    named: list[str] = Field(
        default_factory=list[str], description="Files the agent's answers name, as they name them"
    )


class RunBrief(Model):
    """A run without its evidence, for lists that span projects."""

    id: int
    repo: str
    intent: str | None
    mode: Mode
    status: loop.Status
    closed: loop.Closed | None
    interrupted: bool


class MemoryView(memory.Memory):
    stale: str | None = Field(
        description="Why the fact no longer matches the repository; such a fact is not used"
    )


class Diff(Model):
    text: str = Field(description="Unified diff of the run against its base")
    truncated: bool


class TakeResult(Model):
    run: RunView
    files: list[str]


class DoctorFinding(Model):
    name: str
    level: doctor.Level
    detail: str
    fix: str


class RunEvent(Model):
    run: RunView


class Created(Model):
    number: int


class Ok(Model):
    ok: bool = True


class PathsParams(RepoParams):
    paths: list[str] = Field(min_length=1, max_length=vcs.FILES_LIMIT)


class FileDiffParams(RepoParams):
    path: str
    staged: bool = Field(description="The staged change, rather than what is not staged yet")


class PutBackParams(RepoParams):
    id: str = Field(description="One of `git.status`'s discarded changes")


class OpenFileParams(RepoParams):
    path: str = Field(description="Relative to the repository")
    line: int = Field(default=1, ge=1)
    run_id: int | None = Field(
        default=None, description="Open this run's copy of the file while the run has one"
    )
    editor: str | None = Field(default=None, description="null: the first one installed")


class HunksParams(FileDiffParams):
    hunks: list[int] = Field(min_length=1, description="Positions in the diff, from 0")
    digest: str = Field(description="`FileDiff.digest` of the diff they were picked from")


class CommitParams(RepoParams):
    message: str = Field(max_length=20_000)
    staged: str = Field(description="`GitStatus.staged` as shown to the user")
    hooks: bool = Field(description="Run the repository's hooks, which needs trust")


class LogParams(RepoParams):
    limit: int = Field(default=50, ge=1, le=200)
    skip: int = Field(default=0, ge=0)


class ShowParams(RepoParams):
    sha: str


class SwitchParams(RepoParams):
    branch: str = Field(max_length=200)
    create: bool = False


class PushParams(RepoParams):
    """What the user confirmed. Core refuses when the branch or the target moved since."""

    target: vcs.PushTarget
    head: str
    hooks: bool = Field(description="Run the repository's pre-push hook, which needs trust")


class PullsParams(RepoParams):
    state: Literal["open", "closed", "merged", "all"] = "open"


class PullParams(RepoParams):
    number: int = Field(ge=1)


class ProposeParams(RepoParams):
    base: str | None = Field(default=None, description="null: the default branch")


class CreateParams(RepoParams):
    """Publishes exactly this text."""

    pull: forge.NewPull


class CommentParams(PullParams):
    """Publishes exactly this text."""

    body: str = Field(min_length=1, max_length=60_000)
    reply_to: int | None = Field(default=None, description="A review comment's id")


class ReviewParams(PullParams):
    reviewer: Choice | None = Field(
        default=None, description="null: what the settings say for review"
    )


# Each method's params model and result type. The server dispatches `runs.start` to
# `Server.runs_start`; the schema and TypeScript exports read the same table.
METHODS: dict[str, tuple[type[BaseModel], Any]] = {
    "initialize": (NoParams, Initialized),
    "doctor": (RepoParams, list[DoctorFinding]),
    "projects.list": (NoParams, list[Project]),
    "projects.add": (RepoParams, Project),
    "projects.remove": (RepoParams, Ok),
    "route": (RouteParams, intent.Route),
    "compile": (CompileParams, CompileResult),
    "tree.preview": (TreeParams, Tree),
    "budget.propose": (BudgetParams, budget.Budget),
    "runs.start": (StartParams, Started),
    "runs.list": (RepoParams, list[RunView]),
    "runs.open": (NoParams, list[RunBrief]),
    "runs.search": (RunSearchParams, list[RunBrief]),
    "runs.show": (RunParams, RunView),
    "runs.cancel": (RunParams, Ok),
    "runs.resume": (ResumeParams, RunView),
    "runs.reply": (ReplyParams, RunView),
    "runs.check": (RunParams, RunView),
    "runs.diff": (RunParams, Diff),
    "runs.take": (RunParams, TakeResult),
    "runs.drop": (RunParams, RunView),
    "trust.show": (RepoParams, trust.Trust),
    "trust.grant": (RepoParams, trust.Trust),
    "trust.revoke": (RepoParams, trust.Trust),
    "providers.list": (NoParams, list[catalog.Provider]),
    "settings.get": (SettingsParams, config.SettingsView),
    "settings.set": (SettingsSetParams, config.SettingsView),
    "usage.report": (UsageParams, usage.UsageReport),
    "usage.insights": (UsageInsightsParams, insights.Insights),
    "usage.calls": (UsageCallsParams, list[usage.ModelCall]),
    "usage.limits": (NoParams, list[catalog.ProviderLimits]),
    "usage.export": (UsageExportParams, Ok),
    "attachments.add": (AttachmentParams, attachments.Attachment),
    "files.search": (FilesParams, list[str]),
    "skills.list": (RepoParams, list[extensions.Skill]),
    "extensions.list": (RepoParams, extensions.Extensions),
    "editor.list": (NoParams, list[editor.Editor]),
    "editor.open": (OpenFileParams, Ok),
    "git.status": (RepoParams, vcs.GitStatus),
    "git.diff": (FileDiffParams, vcs.FileDiff),
    "git.stage": (PathsParams, vcs.GitStatus),
    "git.unstage": (PathsParams, vcs.GitStatus),
    "git.discard": (PathsParams, vcs.GitStatus),
    "git.put_back": (PutBackParams, vcs.GitStatus),
    "git.stage_hunks": (HunksParams, vcs.GitStatus),
    "git.propose": (RepoParams, vcs.MessageProposal),
    "git.commit": (CommitParams, vcs.Commit),
    "git.log": (LogParams, list[vcs.Commit]),
    "git.show": (ShowParams, vcs.CommitDetail),
    "git.branches": (RepoParams, list[vcs.Branch]),
    "git.switch": (SwitchParams, vcs.GitStatus),
    "git.worktrees": (RepoParams, list[vcs.Worktree]),
    "git.fetch": (RepoParams, vcs.GitStatus),
    "git.pull": (RepoParams, vcs.GitStatus),
    "git.push": (PushParams, vcs.GitStatus),
    "pulls.state": (RepoParams, forge.ForgeState),
    "pulls.list": (PullsParams, list[forge.PullSummary]),
    "pulls.show": (PullParams, forge.Pull),
    "pulls.diff": (PullParams, Diff),
    "pulls.propose": (ProposeParams, forge.PullProposal),
    "pulls.create": (CreateParams, Created),
    "pulls.comment": (CommentParams, Ok),
    "pulls.review": (ReviewParams, loop.Review),
    "pulls.open": (PullParams, Ok),
    "memory.list": (RepoParams, list[MemoryView]),
    "memory.add": (MemoryAddParams, memory.Memory),
    "memory.confirm": (MemoryParams, memory.Memory),
    "memory.reject": (MemoryParams, memory.Memory),
    "memory.forget": (MemoryParams, memory.Memory),
    "memory.repin": (MemoryParams, memory.Memory),
    "memory.events": (RepoParams, list[memory.Event]),
    "memory.revert": (MemoryRevertParams, memory.Memory),
}

# Methods that wait for another program. They answer from their own thread, so a slow CLI does
# not hold up the rest of the app.
SLOW = frozenset(
    {
        "doctor",
        "providers.list",
        "usage.limits",
        "editor.open",
        "attachments.add",
        "files.search",
        "skills.list",
        "extensions.list",
        *(m for m in METHODS if m.startswith(("git.", "pulls."))),
    }
)


# Server ----------------------------------------------------------------------------------


def _repo(p: RepoParams) -> Repo:
    path = Path(p.repo).expanduser()
    if not path.is_dir():
        raise RpcError(INVALID_PARAMS, f"{p.repo} is not a directory")
    return scan(path)


def _git[T](p: RepoParams, ask: Callable[[Path], T]) -> T:
    path = Path(p.repo).expanduser()
    if not path.is_dir():
        raise RpcError(INVALID_PARAMS, f"{p.repo} is not a directory")
    try:
        return ask(vcs.toplevel(path))
    except (vcs.GitRefused, forge.ForgeRefused) as e:
        raise RpcError(REFUSED, str(e)) from e


def _project(repo: Repo) -> Project:
    checks = {
        r: c.command for r in ("test", "lint", "typecheck", "check") if (c := repo.command(r))
    }
    return Project(
        root=str(repo.root),
        name=repo.root.name,
        is_git=repo.is_git,
        branch=repo.git("branch", "--show-current") or None,
        languages=[name for name, _ in repo.languages],
        checks=checks,
        trust=trust.status(repo).level,
    )


NAMED = re.compile(r"(?<![\w/.-])((?:[\w.@-]+/)*[\w@-][\w.@-]*\.\w+)")
NAMED_MAX = 100


def _named(state: loop.RunState) -> list[str]:
    """The files that the agent's words name and that are there, so the app can open them."""
    if state.status is loop.Status.RUNNING:
        return []
    said = "\n".join([*(x.answer or "" for x in state.exchanges), state.message or ""])
    root = Path(state.worktree if state.closed is None else state.repo)
    for place in {state.worktree, state.repo}:
        said = said.replace(f"{place}/", "")
    seen = list(dict.fromkeys(NAMED.findall(said)))[: NAMED_MAX * 5]
    return [p for p in seen if ".." not in p and (root / p).is_file()][:NAMED_MAX]


def _method(line: str) -> str | None:
    """The method a request names, or None when it is malformed; `handle` says what is wrong."""
    try:
        message: object = json.loads(line)
    except json.JSONDecodeError:
        return None
    return str(cast(dict[str, Any], message).get("method")) if isinstance(message, dict) else None


def _choice(provider: str, model: str | None, effort: str | None) -> Choice:
    try:
        return Choice.model_validate({"provider": provider, "model": model, "effort": effort})
    except ValidationError as e:
        raise RpcError(INVALID_PARAMS, str(e)) from e


class Server:
    def __init__(self, out: TextIO, poll: float = 0.3) -> None:
        self._out = out
        self._write_lock = threading.Lock()
        self._children: dict[int, subprocess.Popen[bytes]] = {}
        self._watched: dict[int, tuple[str, tuple[object, ...] | None]] = {}
        self._watch_lock = threading.Lock()
        self._stop = threading.Event()
        # One change to a checkout at a time; git itself only reports a held index lock.
        self._git_lock = threading.Lock()
        # One model call at a time from this server, besides the run it drives.
        self._reviewing = threading.Lock()
        self._pool = ThreadPoolExecutor(8, thread_name_prefix="jamnik-slow")
        self._poll = poll
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()
        self.methods: dict[str, tuple[type[BaseModel], Callable[[Any], Any]]] = {
            name: (params, getattr(self, name.replace(".", "_")))
            for name, (params, _) in METHODS.items()
        }

    # Transport

    def serve(self, lines: TextIO) -> None:
        for line in lines:
            if not line.strip():
                continue
            if _method(line) in SLOW:
                self._pool.submit(self.handle, line)
            else:
                self.handle(line)
        self.close()

    def close(self) -> None:
        """Stop watching. Runs keep going in their own processes."""
        self._stop.set()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._thread.join(timeout=2)

    def _send(self, message: dict[str, Any]) -> None:
        with self._write_lock:
            self._out.write(json.dumps(message, separators=(",", ":")) + "\n")
            self._out.flush()

    def notify(self, method: str, params: BaseModel) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params.model_dump(mode="json")})

    def handle(self, line: str) -> None:
        request_id: object = None
        try:
            try:
                parsed: object = json.loads(line)
            except json.JSONDecodeError as e:
                raise RpcError(PARSE_ERROR, f"not JSON: {e}") from e
            if not isinstance(parsed, dict):
                raise RpcError(INVALID_REQUEST, "expected a JSON-RPC request object")
            message = cast(dict[str, Any], parsed)
            method = message.get("method")
            if not isinstance(method, str):
                raise RpcError(INVALID_REQUEST, "expected a JSON-RPC request object")
            request_id = message.get("id")
            entry = self.methods.get(method)
            if entry is None:
                raise RpcError(NO_METHOD, f"unknown method {method}")
            params_type, handler = entry
            try:
                params = params_type.model_validate(message.get("params") or {})
            except ValidationError as e:
                raise RpcError(INVALID_PARAMS, str(e)) from e
            result = handler(params)
            body = TypeAdapter(METHODS[method][1]).dump_python(result, mode="json")
            if request_id is not None:
                self._send({"jsonrpc": "2.0", "id": request_id, "result": body})
        except RpcError as e:
            self._send(
                {"jsonrpc": "2.0", "id": request_id, "error": {"code": e.code, "message": str(e)}}
            )
        except Exception as e:  # a Core bug must not kill the server
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": INTERNAL, "message": f"{type(e).__name__}: {e}"},
                }
            )

    # Runs: child processes and their checkpoints

    def _alive(self, run_id: int) -> bool:
        child = self._children.get(run_id)
        return child is not None and child.poll() is None

    def _interrupted(self, state: loop.RunState) -> bool:
        return (
            state.status is loop.Status.RUNNING
            and not self._alive(state.id)
            and loop.holder(state.id) is None
        )

    def _briefs(self, checkpoints: list[str]) -> list[RunBrief]:
        states = [loop.RunState.model_validate_json(c) for c in checkpoints]
        intents = store.intents({s.compile_id for s in states})
        return [
            RunBrief(
                id=s.id,
                repo=s.repo,
                intent=intents.get(s.compile_id),
                mode=s.mode,
                status=s.status,
                closed=s.closed,
                interrupted=self._interrupted(s),
            )
            for s in states
        ]

    def _follow(self, runs: Sequence[RunView | RunBrief]) -> None:
        """Send events for the runs that are still working."""
        with self._watch_lock:
            for r in runs:
                if r.status is loop.Status.RUNNING and not r.interrupted:
                    self._watched.setdefault(r.id, (r.repo, None))

    def _view(self, state: loop.RunState) -> RunView:
        failure = None
        prefix = f"{state.agent} failed: "
        if state.status is loop.Status.FAILED and state.note:
            failure = classify(state.note.removeprefix(prefix), state.agent)
        entry = store.entry(Path(state.repo), state.compile_id)
        intent = entry.spec.intent if entry else None
        return RunView(
            **state.model_dump(),
            interrupted=self._interrupted(state),
            failure=failure,
            intent=intent,
            report=report.of_run(state),
            spend=usage.of_run(state),
            reads=guard.describe(state.protection) if state.protection else None,
            named=_named(state),
        )

    def _watch(self) -> None:
        while not self._stop.wait(self._poll):
            with self._watch_lock:
                watched = list(self._watched.items())
            for run_id, (repo, seen) in watched:
                state = loop.load(Path(repo), run_id)
                if state is None:
                    continue
                view = self._view(state)
                if view.interrupted and loop.load(Path(repo), run_id) != state:
                    continue  # it ended between the two looks; the next round sees how
                signature = (
                    view.phase,
                    view.status,
                    view.tokens,
                    view.closed,
                    view.interrupted,
                    view.live,
                )
                if signature != seen:
                    self.notify("run.event", RunEvent(run=view))
                finished = view.status is not loop.Status.RUNNING or view.interrupted
                with self._watch_lock:
                    if finished and not self._alive(run_id):
                        self._watched.pop(run_id, None)
                    else:
                        self._watched[run_id] = (repo, signature)

    def _load(self, p: RunParams) -> loop.RunState:
        state = loop.load(_repo(p).root, p.run_id)
        if state is None:
            raise RpcError(REFUSED, f"no run #{p.run_id} for this repository")
        return state

    # Methods

    def initialize(self, _: NoParams) -> Initialized:
        core = core_version()
        return Initialized(
            protocol=PROTOCOL,
            core_version=core,
            methods=sorted(self.methods),
            home=str(Path.home()),
            data_dir=str(store.db_path().parent),
        )

    def doctor(self, p: RepoParams) -> list[DoctorFinding]:
        return [
            DoctorFinding(name=f.name, level=f.level, detail=f.detail, fix=f.fix)
            for f in doctor.checks(_repo(p))
        ]

    def trust_show(self, p: RepoParams) -> trust.Trust:
        return trust.status(_repo(p))

    def trust_grant(self, p: RepoParams) -> trust.Trust:
        try:
            return trust.grant(_repo(p))
        except trust.Untrusted as e:
            raise RpcError(REFUSED, str(e)) from e

    def trust_revoke(self, p: RepoParams) -> trust.Trust:
        return trust.revoke(_repo(p))

    def projects_list(self, _: NoParams) -> list[Project]:
        return [_project(scan(Path(root))) for root in store.projects() if Path(root).is_dir()]

    def projects_add(self, p: RepoParams) -> Project:
        repo = _repo(p)
        store.add_project(repo.root)
        return _project(repo)

    def projects_remove(self, p: RepoParams) -> Ok:
        store.remove_project(Path(p.repo).expanduser().resolve())
        return Ok()

    def route(self, p: RouteParams) -> intent.Route:
        return intent.route(p.request)

    def compile(self, p: CompileParams) -> CompileResult:
        repo = _repo(p)
        choice = (
            _choice("offline", None, None)
            if p.help is not Help.SPEC
            else _choice(p.backend, p.model, p.effort)
            if p.backend
            else config.resolve("compile", repo.root).choice
        )
        try:
            backend = make_backend(choice.provider, choice.model, choice.effort)
            basis = self._answer(p, p.basis_run)
            with tree.read(repo, p.ref) as at:
                compiled = compile_task(p.request, at, backend, p.answers, p.mode, basis)
            works_on = tree.preview(repo, p.ref, compiled.spec.mode in EDITING and repo.is_git)
        except BackendError as e:
            raise RpcError(REFUSED, f"{choice.provider} compile failed: {e}") from e
        except tree.NoSuchCommit as e:
            raise RpcError(REFUSED, str(e)) from e
        # A question compiles offline whatever the settings say, so name what really happened.
        used = backend if compiled.usage else None
        compile_id = store.record(
            repo.root,
            used.name if used else "offline",
            used.model if used else None,
            compiled.spec,
            compiled.usage,
            used.reasoning_effort if used else None,
        )
        prompt = render(compiled.spec, Target.MARKDOWN, help=p.help)
        return CompileResult(
            compile_id=compile_id,
            spec=compiled.spec,
            ready=compiled.spec.ready or p.help is not Help.SPEC,
            prompt=prompt,
            tokens=estimate_tokens(prompt),
            tree=works_on,
        )

    def _answer(self, p: RepoParams, run_id: int | None) -> str:
        if run_id is None:
            return ""
        state = self._load(RunParams(repo=p.repo, run_id=run_id))
        said = next((x.answer for x in reversed(state.exchanges) if x.answer), "")
        return said if not state.isolated else ""  # what a change said is not where to look next

    def tree_preview(self, p: TreeParams) -> Tree:
        repo = _repo(p)
        try:
            return tree.preview(repo, p.ref, p.mode in EDITING and repo.is_git)
        except tree.NoSuchCommit as e:
            raise RpcError(REFUSED, str(e)) from e

    def budget_propose(self, p: BudgetParams) -> budget.Budget:
        repo = _repo(p)
        entry = store.entry(repo.root, p.compile_id) if p.compile_id is not None else None
        spec = entry.spec if entry else None
        return budget.propose(p.mode, p.agent, repo, spec, p.effort, config.caps(repo.root))

    def runs_start(self, p: StartParams) -> Started:
        repo = _repo(p)
        entry = store.entry(repo.root, p.compile_id)
        if entry is None:
            raise RpcError(REFUSED, f"no compile #{p.compile_id} for this repository")
        if not entry.spec.ready and p.help is Help.SPEC:
            raise RpcError(REFUSED, "the spec has open questions or errors; answer them first")
        self._refuse_if_busy()
        mode = entry.spec.mode
        agent = (
            _choice(p.agent, p.agent_model, p.effort)
            if p.agent
            else config.resolve("review" if mode is Mode.REVIEW else "implement", repo.root).choice
        )
        reviewer = config.resolve("review", repo.root, p.reviewer)
        if reviewer.choice.provider == "offline":
            raise RpcError(INVALID_PARAMS, "a review needs an agent CLI: claude or codex")
        chosen = budget.Caps(max_tokens=p.max_tokens, max_usd=p.max_usd, max_context=p.max_context)
        caps = config.caps(repo.root)
        spend = budget.propose(mode, agent.provider, repo, entry.spec, agent.effort, caps, chosen)
        if spend.problem:
            raise RpcError(REFUSED, f"{spend.problem} Remove it to start.")
        limits = loop.limits_for(
            mode,
            p.max_rounds,
            spend.tokens,
            spend.usd,
            p.level,
            spend.context,
            spend.basis,
            p.help,
        )
        basis = None
        if p.basis_run is not None:
            basis = self._load(RunParams(repo=p.repo, run_id=p.basis_run))
        images = self._pictures(agent.provider, p.images)
        try:
            state = loop.start(
                entry.spec,
                p.compile_id,
                repo,
                "" if mode is Mode.VERIFY else agent.provider,
                None if mode is Mode.VERIFY else agent.model,
                limits,
                p.user_tools,
                agent.effort,
                None if reviewer.scope is config.Scope.DEFAULT else reviewer.choice,
                ref=p.ref,
                basis=basis,
                carry=p.carry,
                help=p.help,
                images=images,
            )
        except trust.Untrusted as e:
            raise RpcError(REFUSED, str(e)) from e
        except (ValueError, subprocess.CalledProcessError) as e:
            raise RpcError(REFUSED, f"cannot start a run: {e}") from e
        self._spawn(state, p.review and p.help is Help.SPEC)
        return Started(run_id=state.id)

    def _pictures(self, agent: str, images: list[str]) -> list[str]:
        if images and not AGENTS[agent].sees_images:
            raise RpcError(REFUSED, f"JAMNIK cannot send pictures to {agent.capitalize()} yet")
        try:
            return attachments.paths(images)
        except attachments.AttachmentRefused as e:
            raise RpcError(REFUSED, str(e)) from e

    def _refuse_if_busy(self) -> None:
        """One agent run at a time. Provider plans assume ordinary, individual use, and the
        resource policy forbids parallel model calls (docs/PROVIDER-COMPLIANCE.md, P-07)."""
        if self._reviewing.locked():
            raise RpcError(REFUSED, "a pull request review is still working; wait for it first")
        with self._watch_lock:
            active = [i for i, child in self._children.items() if child.poll() is None]
        if active:
            raise RpcError(
                REFUSED, f"run #{active[0]} is still working; wait for it or cancel it first"
            )

    def _spawn(self, state: loop.RunState, review: bool) -> None:
        logs = store.db_path().parent / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        # Isolated (-I), like the bundled Core: PYTHONPATH and user site-packages cannot change
        # the code a run executes.
        cmd = [sys.executable, "-I", "-m", "jamnik", "run", "--resume", str(state.id)]
        cmd += ["-C", state.repo, "--review" if review else "--no-review"]
        with (logs / f"run-{state.id}.log").open("ab") as log:
            child = subprocess.Popen(  # fixed argv, no shell
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        with self._watch_lock:
            self._children[state.id] = child
            self._watched[state.id] = (state.repo, None)

    def runs_list(self, p: RepoParams) -> list[RunView]:
        repo = _repo(p)
        views = [
            self._view(loop.RunState.model_validate_json(r)) for r in store.runs(repo.root, 50)
        ]
        self._follow(views)
        return views

    def runs_open(self, _: NoParams) -> list[RunBrief]:
        # An answer waits for nothing, so a finished read-only run is not open.
        briefs = [
            b
            for b in self._briefs(store.open_runs())
            if b.mode in EDITING or b.status is loop.Status.RUNNING
        ]
        self._follow(briefs)
        return briefs

    def runs_search(self, p: RunSearchParams) -> list[RunBrief]:
        repo = _repo(RepoParams(repo=p.repo)).root if p.repo else None
        return self._briefs(store.search_runs(p.query, repo, p.limit))

    def runs_show(self, p: RunParams) -> RunView:
        return self._view(self._load(p))

    def runs_cancel(self, p: RunParams) -> Ok:
        state = self._load(p)
        child = self._children.get(state.id)
        pid = child.pid if child is not None and child.poll() is None else loop.holder(state.id)
        if pid is None:
            raise RpcError(REFUSED, f"run #{state.id} is not running")
        try:
            os.killpg(os.getpgid(pid), signal.SIGINT)
        except ProcessLookupError as e:
            raise RpcError(REFUSED, f"run #{state.id} already stopped") from e
        return Ok()

    def runs_resume(self, p: ResumeParams) -> RunView:
        """Continue an interrupted run from its last checkpoint, in a new child process."""
        state = self._load(p)
        if not self._view(state).interrupted:
            now = "still running" if state.status is loop.Status.RUNNING else state.status.value
            raise RpcError(REFUSED, f"run #{state.id} is {now}; only an interrupted run resumes")
        self._refuse_if_busy()
        try:
            trust.require(Path(state.repo))
        except trust.Untrusted as e:
            raise RpcError(REFUSED, str(e)) from e
        self._spawn(state, p.review)
        return self._view(state)

    def runs_reply(self, p: ReplyParams) -> RunView:
        """Another turn in the run's session, on the user's account."""
        self._refuse_if_busy()
        state = self._load(p)
        try:
            trust.require(Path(state.repo))
            asked = budget.Caps(
                max_tokens=p.max_tokens, max_usd=p.max_usd, max_context=p.max_context
            ).model_dump(exclude_none=True)
            limits = None
            if asked:
                basis = {"basis": ["Chosen when the run went on"]} if p.max_tokens else {}
                limits = state.limits.model_copy(update=asked | basis)
            images = self._pictures(state.agent, p.images)
            state = loop.reply(state, p.text, p.mode, limits, images)
        except (trust.Untrusted, loop.ReplyRefused) as e:
            raise RpcError(REFUSED, str(e)) from e
        self._spawn(state, p.review and state.help is Help.SPEC)
        return self._view(state)

    def runs_check(self, p: RunParams) -> RunView:
        """The repository's checks on a finished change. No model is called."""
        self._refuse_if_busy()
        try:
            state = loop.recheck(self._load(p))
        except loop.ReplyRefused as e:
            raise RpcError(REFUSED, str(e)) from e
        self._spawn(state, review=False)
        return self._view(state)

    def runs_diff(self, p: RunParams) -> Diff:
        state = self._load(p)
        if not state.isolated:
            raise RpcError(REFUSED, f"run #{state.id} changed nothing")
        if state.closed or not Path(state.worktree).is_dir():
            raise RpcError(REFUSED, f"run #{state.id} has no worktree any more")
        text, truncated = loop.peek(state)
        return Diff(text=text, truncated=truncated)

    def runs_take(self, p: RunParams) -> TakeResult:
        try:
            state, files = loop.take(self._load(p))
        except (loop.TakeRefused, loop.RunBusy) as e:
            raise RpcError(REFUSED, str(e)) from e
        return TakeResult(run=self._view(state), files=files)

    def runs_drop(self, p: RunParams) -> RunView:
        try:
            return self._view(loop.drop(self._load(p)))
        except loop.RunBusy as e:
            raise RpcError(REFUSED, str(e)) from e

    def providers_list(self, _: NoParams) -> list[catalog.Provider]:
        return catalog.providers()

    def settings_get(self, p: SettingsParams) -> config.SettingsView:
        return config.view(_repo(RepoParams(repo=p.repo)).root if p.repo else None)

    def settings_set(self, p: SettingsSetParams) -> config.SettingsView:
        root = _repo(RepoParams(repo=p.repo)).root if p.repo else None
        try:
            config.save(root, p.settings)
        except config.BadSettings as e:
            raise RpcError(INVALID_PARAMS, str(e)) from e
        return config.view(root)

    def usage_report(self, p: UsageParams) -> usage.UsageReport:
        return usage.report(p.filter, p.bucket)

    def usage_insights(self, p: UsageInsightsParams) -> insights.Insights:
        return insights.find(p.filter)

    def usage_calls(self, p: UsageCallsParams) -> list[usage.ModelCall]:
        root = str(_repo(p).root)
        return [c for c in usage.task_calls(p.run_id, p.compile_id) if c.repo == root]

    def usage_limits(self, _: NoParams) -> list[catalog.ProviderLimits]:
        return catalog.limits()

    def usage_export(self, p: UsageExportParams) -> Ok:
        path = Path(p.path)
        if not path.is_absolute() or path.suffix not in {".csv", ".json"}:
            raise RpcError(INVALID_PARAMS, "export to a .csv or .json file")
        try:
            path.write_text(usage.export(p.filter, path.suffix))
        except OSError as e:
            raise RpcError(REFUSED, f"cannot write {path}: {e.strerror}") from e
        return Ok()

    def attachments_add(self, p: AttachmentParams) -> attachments.Attachment:
        try:
            return attachments.keep(p.data)
        except attachments.AttachmentRefused as e:
            raise RpcError(REFUSED, str(e)) from e

    def files_search(self, p: FilesParams) -> list[str]:
        return find_files(_repo(p).files, p.query, p.limit)

    def skills_list(self, p: RepoParams) -> list[extensions.Skill]:
        return extensions.skills(_repo(p).root)

    def extensions_list(self, p: RepoParams) -> extensions.Extensions:
        return extensions.found(_repo(p).root)

    def editor_list(self, _: NoParams) -> list[editor.Editor]:
        return editor.installed()

    def editor_open(self, p: OpenFileParams) -> Ok:
        root = _repo(p).root
        if p.run_id is not None:
            state = self._load(RunParams(repo=p.repo, run_id=p.run_id))
            if state.closed is None and Path(state.worktree).is_dir():
                root = Path(state.worktree)
        try:
            editor.open_file(root, p.path, p.line, p.editor)
        except editor.EditorRefused as e:
            raise RpcError(REFUSED, str(e)) from e
        return Ok()

    def git_status(self, p: RepoParams) -> vcs.GitStatus:
        return _git(p, vcs.status)

    def git_diff(self, p: FileDiffParams) -> vcs.FileDiff:
        return _git(p, lambda root: vcs.diff(root, p.path, p.staged))

    def _change(self, p: RepoParams, change: Callable[[Path], object]) -> vcs.GitStatus:
        def both(root: Path) -> vcs.GitStatus:
            with self._git_lock:
                change(root)
            return vcs.status(root)

        return _git(p, both)

    def git_stage(self, p: PathsParams) -> vcs.GitStatus:
        return self._change(p, lambda root: vcs.stage(root, p.paths))

    def git_unstage(self, p: PathsParams) -> vcs.GitStatus:
        return self._change(p, lambda root: vcs.unstage(root, p.paths))

    def git_discard(self, p: PathsParams) -> vcs.GitStatus:
        return self._change(p, lambda root: vcs.discard(root, p.paths))

    def git_put_back(self, p: PutBackParams) -> vcs.GitStatus:
        return self._change(p, lambda root: vcs.put_back(root, p.id))

    def git_stage_hunks(self, p: HunksParams) -> vcs.GitStatus:
        return self._change(
            p, lambda root: vcs.stage_hunks(root, p.path, p.hunks, p.digest, p.staged)
        )

    def git_propose(self, p: RepoParams) -> vcs.MessageProposal:
        return _git(p, vcs.propose_message)

    def git_commit(self, p: CommitParams) -> vcs.Commit:
        with self._git_lock:
            return _git(p, lambda root: vcs.commit(root, p.message, p.staged, p.hooks))

    def git_log(self, p: LogParams) -> list[vcs.Commit]:
        return _git(p, lambda root: vcs.log(root, p.limit, p.skip))

    def git_show(self, p: ShowParams) -> vcs.CommitDetail:
        return _git(p, lambda root: vcs.show(root, p.sha))

    def git_branches(self, p: RepoParams) -> list[vcs.Branch]:
        return _git(p, vcs.branches)

    def git_switch(self, p: SwitchParams) -> vcs.GitStatus:
        return self._change(p, lambda root: vcs.switch(root, p.branch, p.create))

    def git_worktrees(self, p: RepoParams) -> list[vcs.Worktree]:
        return _git(p, vcs.worktrees)

    def git_fetch(self, p: RepoParams) -> vcs.GitStatus:
        return self._change(p, vcs.fetch_remote)

    def git_pull(self, p: RepoParams) -> vcs.GitStatus:
        return self._change(p, vcs.pull)

    def git_push(self, p: PushParams) -> vcs.GitStatus:
        return self._change(p, lambda root: vcs.push(root, p.target, p.head, p.hooks))

    def _forge[T](self, p: RepoParams, ask: Callable[[forge.Forge], T]) -> T:
        def on(root: Path) -> T:
            found = forge.forge_for(root)
            if isinstance(found, forge.ForgeState):
                raise forge.ForgeRefused(found.reason or "pull requests are not available")
            return ask(found)

        return _git(p, on)

    def pulls_state(self, p: RepoParams) -> forge.ForgeState:
        def ask(root: Path) -> forge.ForgeState:
            found = forge.forge_for(root)
            return found if isinstance(found, forge.ForgeState) else found.state()

        return _git(p, ask)

    def pulls_list(self, p: PullsParams) -> list[forge.PullSummary]:
        return self._forge(p, lambda f: f.pulls(p.state))

    def pulls_show(self, p: PullParams) -> forge.Pull:
        return self._forge(p, lambda f: f.pull(p.number))

    def pulls_diff(self, p: PullParams) -> Diff:
        text = forge.visible(self._forge(p, lambda f: f.diff(p.number)))
        return Diff(text=text[: vcs.DIFF_LIMIT], truncated=len(text) > vcs.DIFF_LIMIT)

    def pulls_propose(self, p: ProposeParams) -> forge.PullProposal:
        return _git(p, lambda root: forge.propose(root, p.base))

    def pulls_create(self, p: CreateParams) -> Created:
        # Reading it back is another call: if that failed here, a published pull request would
        # look as if it had not been.
        return Created(number=self._forge(p, lambda f: f.create(p.pull)))

    def pulls_comment(self, p: CommentParams) -> Ok:
        def post(f: forge.Forge) -> None:
            if p.reply_to:
                f.reply(p.number, p.reply_to, p.body)
            else:
                f.comment(p.number, p.body)

        self._forge(p, post)
        return Ok()

    def pulls_review(self, p: ReviewParams) -> loop.Review:
        """Starts one model call on the user's account. Nothing is posted."""
        root = _git(p, lambda r: r)
        choice = p.reviewer or config.resolve("review", root).choice
        self._refuse_if_busy()
        if not self._reviewing.acquire(blocking=False):
            raise RpcError(REFUSED, "another review is still working")
        try:
            backend = make_backend(choice.provider, choice.model, choice.effort)
            if backend is None:
                raise RpcError(REFUSED, "a review needs an agent CLI: claude or codex")
            pull, diff = self._forge(p, lambda f: (f.pull(p.number), f.diff(p.number)))
            return _git(p, lambda r: forge.review(r, pull, diff, backend))
        except (BackendError, ValidationError) as e:
            raise RpcError(REFUSED, f"the review failed: {e}") from e
        finally:
            self._reviewing.release()

    def pulls_open(self, p: PullParams) -> Ok:
        self._forge(p, lambda f: f.open(p.number))
        return Ok()

    def memory_list(self, p: RepoParams) -> list[MemoryView]:
        repo = _repo(p)
        return [
            MemoryView(**m.model_dump(), stale=memory.staleness(repo, m))
            for m in memory.listing(repo)
        ]

    def memory_events(self, p: RepoParams) -> list[memory.Event]:
        return memory.events(_repo(p))

    def memory_add(self, p: MemoryAddParams) -> memory.Memory:
        def add(repo: Repo, _: int) -> memory.Memory:
            return memory.add(repo, p.claim, p.source, p.user)

        return self._memory(add, p, 0)

    def memory_revert(self, p: MemoryRevertParams) -> memory.Memory:
        return self._memory(memory.revert, p, p.event_id)

    def memory_repin(self, p: MemoryParams) -> memory.Memory:
        return self._memory(memory.repin, p, p.memory_id)

    def _memory(
        self, action: Callable[[Repo, int], memory.Memory], p: RepoParams, target: int
    ) -> memory.Memory:
        try:
            return action(_repo(p), target)
        except memory.MemoryRefused as e:
            raise RpcError(REFUSED, str(e)) from e

    def memory_confirm(self, p: MemoryParams) -> memory.Memory:
        return self._memory(memory.confirm, p, p.memory_id)

    def memory_reject(self, p: MemoryParams) -> memory.Memory:
        return self._memory(memory.reject, p, p.memory_id)

    def memory_forget(self, p: MemoryParams) -> memory.Memory:
        return self._memory(memory.forget, p, p.memory_id)


# Contract export -------------------------------------------------------------------------


def _present(node: Any) -> None:
    """Core always sends every field of a result, defaults included: mark them required."""
    if isinstance(node, dict):
        obj = cast(dict[str, Any], node)
        if obj.get("type") == "object" and "properties" in obj:
            obj["required"] = list(obj["properties"])
        for value in obj.values():
            _present(value)
    elif isinstance(node, list):
        for value in cast(list[Any], node):
            _present(value)


def _contract() -> tuple[dict[str, Any], dict[str, tuple[Any, Any]], Any]:
    """Every definition, and each method's params and result schema, sharing one $defs.

    A type used in both directions is two types on the wire: a request may leave out defaults, a
    result never does. The request form is then named `<Type>Input`."""
    defs: dict[str, Any] = {}

    def add(found: dict[str, Any]) -> None:
        for name, definition in found.items():
            # Two Core types with one name would silently become one type in the contract.
            if defs.setdefault(name, definition) != definition:
                raise ValueError(f"two different types are named {name} in the protocol")

    def schema(t: Any, mode: Literal["validation", "serialization"]) -> Any:
        s = TypeAdapter(t).json_schema(mode=mode, ref_template="#/$defs/{model}")
        if mode == "serialization":
            _present(s)
        found = dict(s.pop("$defs", {}))
        out = s
        if isinstance(t, type) and issubclass(t, BaseModel):
            found[t.__name__] = s
            out = {"$ref": f"#/$defs/{t.__name__}"}
        if mode == "validation":
            found, out = _as_input(found, out, defs)
        add(found)
        return out

    event = schema(RunEvent, "serialization")
    results = {name: schema(result, "serialization") for name, (_, result) in METHODS.items()}
    methods = {
        name: (schema(params, "validation"), results[name]) for name, (params, _) in METHODS.items()
    }
    return defs, methods, event


def _as_input(found: dict[str, Any], out: Any, defs: dict[str, Any]) -> tuple[dict[str, Any], Any]:
    """`found` with `Input` added to the name of every type that differs from the result type of
    that name, or that refers to one that does."""
    renamed: set[str] = set()

    def rename(node: Any) -> Any:
        text = json.dumps(node)
        for name in renamed:
            text = text.replace(f'"#/$defs/{name}"', f'"#/$defs/{name}Input"')
        return json.loads(text)

    while clash := {
        n for n, d in found.items() if n in defs and n not in renamed and rename(d) != defs[n]
    }:
        renamed |= clash
    return {f"{n}Input" if n in renamed else n: rename(d) for n, d in found.items()}, rename(out)


def schema() -> dict[str, Any]:
    defs, methods, event = _contract()
    return {
        "protocol": PROTOCOL,
        "methods": {n: {"params": p, "result": r} for n, (p, r) in methods.items()},
        "notifications": {"run.event": event},
        "$defs": defs,
    }


_SCALARS = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean"}
_SCALARS["null"] = "null"


def _ts(s: Any) -> str:
    """One JSON Schema node as a TypeScript type."""
    if "$ref" in s:
        out = s["$ref"].rsplit("/", 1)[-1]
    elif "const" in s:
        out = json.dumps(s["const"])
    elif "enum" in s:
        out = " | ".join(json.dumps(v) for v in s["enum"])
    elif union := s.get("anyOf") or s.get("oneOf"):
        out = " | ".join(dict.fromkeys(_ts(x) for x in union))
    elif s.get("type") == "array":
        item = _ts(s.get("items", {}))
        out = f"({item})[]" if " | " in item else f"{item}[]"
    elif s.get("type") == "object" and "properties" in s:
        out = _object(s)
    elif s.get("type") == "object":
        extra = s.get("additionalProperties")
        out = f"Record<string, {_ts(extra) if isinstance(extra, dict) else 'unknown'}>"
    else:
        out = _SCALARS.get(s.get("type", ""), "unknown")
    return out


def _object(s: dict[str, Any], indent: str = "") -> str:
    required = set(s.get("required", []))
    lines = ["{"]
    for name, prop in s.get("properties", {}).items():
        if "description" in prop:
            lines.append(f"{indent}  /** {prop['description']} */")
        optional = "" if name in required else "?"
        lines.append(f"{indent}  {name}{optional}: {_ts(prop)};")
    lines.append(f"{indent}}}")
    return "\n".join(lines)


def typescript() -> str:
    """The protocol as TypeScript. Generated; the desktop app imports it, a test keeps it fresh."""
    defs, methods, event = _contract()
    out = [
        "// Generated by `jamnik serve --typescript` from jamnik/runtime.py. Do not edit.",
        f'export const PROTOCOL = "{PROTOCOL}";',
        "",
    ]
    for name in sorted(defs):
        d = defs[name]
        doc = d.get("description", "").strip().splitlines()
        if doc:
            out.append(f"/** {' '.join(line.strip() for line in doc)} */")
        if d.get("type") == "object" and "properties" in d:
            out.append(f"export interface {name} {_object(d)}")
        elif d.get("type") == "object":
            out.append(f"export type {name} = Record<string, never>;")
        else:
            out.append(f"export type {name} = {_ts(d)};")
        out.append("")
    out.append("export interface Methods {")
    for name, (params, result) in methods.items():
        out.append(f'  "{name}": {{ params: {_ts(params)}; result: {_ts(result)} }};')
    out.append("}")
    out.append("")
    out.append("export interface Notifications {")
    out.append(f'  "run.event": {_ts(event)};')
    out.append("}")
    return "\n".join(out) + "\n"
