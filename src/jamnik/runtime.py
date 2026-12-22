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
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, TextIO, cast

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from jamnik import core_version, doctor, loop, memory, report, store, trust
from jamnik.backends import BackendError, make_backend
from jamnik.compiler import compile_task
from jamnik.failures import Failure, classify
from jamnik.ir import Model, TaskSpec
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import Repo, scan
from jamnik.report import Report
from jamnik.trust import TrustLevel
from jamnik.verify import VerifyLevel

PROTOCOL = "1.2"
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


class CompileParams(RepoParams):
    request: str = Field(min_length=1)
    backend: Literal["offline", "claude", "codex"] = "offline"
    model: str | None = None
    answers: dict[str, str] = Field(
        default_factory=dict[str, str], description="Question text to the user's answer"
    )


class StartParams(RepoParams):
    compile_id: int
    agent: Literal["claude", "codex"] = "claude"
    agent_model: str | None = None
    max_rounds: int = Field(default=2, ge=0, le=5)
    max_tokens: int = Field(default=loop.Limits().max_tokens, gt=0)
    max_usd: float | None = Field(default=None, gt=0)
    review: bool = True
    user_tools: bool = False
    level: VerifyLevel | None = Field(
        default=None, description="fast, standard, or deep; default picks by the spec's risk"
    )


class RunParams(RepoParams):
    run_id: int


class ResumeParams(RunParams):
    review: bool = True


class MemoryParams(RepoParams):
    memory_id: int


# Results ---------------------------------------------------------------------------------


class Initialized(Model):
    protocol: str
    core_version: str
    methods: list[str]
    home: str = Field(description="The user's home directory, for showing paths as ~/...")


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


class Started(Model):
    run_id: int


class RunView(loop.RunState):
    interrupted: bool = Field(description="Running, but no live process is driving it")
    failure: Failure | None = Field(description="Why the agent failed, when it did")
    intent: str | None = Field(description="What the run's spec asks for")
    report: Report | None = Field(
        default=None, description="What verification found, most urgent first (ADR 0023)"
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


class Ok(Model):
    ok: bool = True


# Each method's params model and result type. The server dispatches `runs.start` to
# `Server.runs_start`; the schema and TypeScript exports read the same table.
METHODS: dict[str, tuple[type[BaseModel], Any]] = {
    "initialize": (NoParams, Initialized),
    "doctor": (RepoParams, list[DoctorFinding]),
    "projects.list": (NoParams, list[Project]),
    "projects.add": (RepoParams, Project),
    "projects.remove": (RepoParams, Ok),
    "compile": (CompileParams, CompileResult),
    "runs.start": (StartParams, Started),
    "runs.list": (RepoParams, list[RunView]),
    "runs.show": (RunParams, RunView),
    "runs.cancel": (RunParams, Ok),
    "runs.resume": (ResumeParams, RunView),
    "runs.diff": (RunParams, Diff),
    "runs.take": (RunParams, TakeResult),
    "runs.drop": (RunParams, RunView),
    "trust.show": (RepoParams, trust.Trust),
    "trust.grant": (RepoParams, trust.Trust),
    "trust.revoke": (RepoParams, trust.Trust),
    "memory.list": (RepoParams, list[memory.Memory]),
    "memory.confirm": (MemoryParams, memory.Memory),
    "memory.reject": (MemoryParams, memory.Memory),
    "memory.forget": (MemoryParams, memory.Memory),
}


# Server ----------------------------------------------------------------------------------


def _repo(p: RepoParams) -> Repo:
    path = Path(p.repo).expanduser()
    if not path.is_dir():
        raise RpcError(INVALID_PARAMS, f"{p.repo} is not a directory")
    return scan(path)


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


class Server:
    def __init__(self, out: TextIO, poll: float = 0.3) -> None:
        self._out = out
        self._write_lock = threading.Lock()
        self._children: dict[int, subprocess.Popen[bytes]] = {}
        self._watched: dict[int, tuple[str, tuple[object, ...] | None]] = {}
        self._watch_lock = threading.Lock()
        self._stop = threading.Event()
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
            if line.strip():
                self.handle(line)
        self.close()

    def close(self) -> None:
        """Stop watching. Runs keep going in their own processes."""
        self._stop.set()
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

    def _view(self, state: loop.RunState) -> RunView:
        interrupted = (
            state.status is loop.Status.RUNNING
            and not self._alive(state.id)
            and loop.holder(state.id) is None
        )
        failure = None
        prefix = f"{state.agent} failed: "
        if state.status is loop.Status.FAILED and state.note:
            failure = classify(state.note.removeprefix(prefix), state.agent)
        entry = store.entry(Path(state.repo), state.compile_id)
        intent = entry.spec.intent if entry else None
        return RunView(
            **state.model_dump(),
            interrupted=interrupted,
            failure=failure,
            intent=intent,
            report=report.of_run(state),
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
                signature = (view.phase, view.status, view.tokens, view.closed, view.interrupted)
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

    def compile(self, p: CompileParams) -> CompileResult:
        repo = _repo(p)
        try:
            compiled = compile_task(p.request, repo, make_backend(p.backend, p.model), p.answers)
        except BackendError as e:
            raise RpcError(REFUSED, f"{p.backend} compile failed: {e}") from e
        compile_id = store.record(repo.root, p.backend, p.model, compiled.spec, compiled.usage)
        prompt = render(compiled.spec, Target.MARKDOWN)
        return CompileResult(
            compile_id=compile_id,
            spec=compiled.spec,
            ready=compiled.spec.ready,
            prompt=prompt,
            tokens=estimate_tokens(prompt),
        )

    def runs_start(self, p: StartParams) -> Started:
        repo = _repo(p)
        entry = store.entry(repo.root, p.compile_id)
        if entry is None:
            raise RpcError(REFUSED, f"no compile #{p.compile_id} for this repository")
        if not entry.spec.ready:
            raise RpcError(REFUSED, "the spec has open questions or errors; answer them first")
        self._refuse_if_busy()
        limits = loop.Limits(
            max_rounds=p.max_rounds, max_tokens=p.max_tokens, max_usd=p.max_usd, level=p.level
        )
        try:
            state = loop.start(
                entry.spec, p.compile_id, repo, p.agent, p.agent_model, limits, p.user_tools
            )
        except trust.Untrusted as e:
            raise RpcError(REFUSED, str(e)) from e
        except (ValueError, subprocess.CalledProcessError) as e:
            raise RpcError(REFUSED, f"cannot start a headless run: {e}") from e
        self._spawn(state, p.review)
        return Started(run_id=state.id)

    def _refuse_if_busy(self) -> None:
        """One agent run at a time. Provider plans assume ordinary, individual use, and the
        resource policy forbids parallel model calls (docs/PROVIDER-COMPLIANCE.md, P-07)."""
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
        with self._watch_lock:
            for v in views:
                if v.status is loop.Status.RUNNING and not v.interrupted:
                    self._watched.setdefault(v.id, (v.repo, None))
        return views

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

    def runs_diff(self, p: RunParams) -> Diff:
        state = self._load(p)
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

    def memory_list(self, p: RepoParams) -> list[memory.Memory]:
        return memory.listing(_repo(p))

    def _memory(
        self, action: Callable[[Repo, int], memory.Memory], p: MemoryParams
    ) -> memory.Memory:
        try:
            return action(_repo(p), p.memory_id)
        except memory.MemoryRefused as e:
            raise RpcError(REFUSED, str(e)) from e

    def memory_confirm(self, p: MemoryParams) -> memory.Memory:
        return self._memory(memory.confirm, p)

    def memory_reject(self, p: MemoryParams) -> memory.Memory:
        return self._memory(memory.reject, p)

    def memory_forget(self, p: MemoryParams) -> memory.Memory:
        return self._memory(memory.forget, p)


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
    """Every definition, and each method's params and result schema, sharing one $defs."""
    defs: dict[str, Any] = {}

    def schema(t: Any, mode: Literal["validation", "serialization"]) -> Any:
        s = TypeAdapter(t).json_schema(mode=mode, ref_template="#/$defs/{model}")
        if mode == "serialization":
            _present(s)
        found = dict(s.pop("$defs", {}))
        if isinstance(t, type) and issubclass(t, BaseModel):
            found[t.__name__] = s
        for name, definition in found.items():
            # Two Core types with one name would silently become one type in the contract.
            if defs.setdefault(name, definition) != definition:
                raise ValueError(f"two different types are named {name} in the protocol")
        if isinstance(t, type) and issubclass(t, BaseModel):
            return {"$ref": f"#/$defs/{t.__name__}"}
        return s

    methods = {
        name: (schema(params, "validation"), schema(result, "serialization"))
        for name, (params, result) in METHODS.items()
    }
    return defs, methods, schema(RunEvent, "serialization")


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
