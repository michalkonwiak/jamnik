"""Outcome benchmark: does a JAMNIK spec make a coding agent ship correct code more often?

    uv run python -m evals.bench validate
    uv run python -m evals.bench run --arms raw,jamnik --repeats 1 --workers 4
    uv run python -m evals.bench report evals/outcome/runs/<run>.jsonl

Each (task, arm, repeat) runs in a fresh temporary git repository. Hidden tests live outside
that repository and are copied in only after the agent finishes. When the compiler asks a
question, or the agent ends without changing a file (it asked, or it gave up), a simulated
user answers with the task's `clarify` text. Results are appended to JSONL so an interrupted
run can resume.
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import cache
from hashlib import sha256
from operator import itemgetter
from pathlib import Path
from statistics import mean
from typing import Annotated, Any

import typer

from evals.quota import BudgetError, RateLimited, check_limit, require_budget
from evals.real import harness
from jamnik.backends import BackendError, CodexCli, CodexTurn, read_codex_turn
from jamnik.compiler import compile_task, strict_schema
from jamnik.providers import agent_env
from jamnik.render import Target, render
from jamnik.repo import scan
from jamnik.report import Report, build
from jamnik.verify import Verdict

ROOT = Path(__file__).parent / "outcome"
RUNS = ROOT / "runs"
PROJECT = ROOT.parents[1]
HIDDEN_DIR = ".bench_hidden"
FIXTURES = "fixtures"
REAL = "real"
# A real task's request is an issue or pull request title; nobody can answer for its author.
REAL_CLARIFY = "No more detail is available. Decide from the repository and say what you assumed."
ARMS = ("raw", "jamnik", "pstack", "jamnik+pstack", "jamnik-offline", "jamnik-loop", "raw-retry")
# The headless loop: offline spec, the agent in a worktree, the fixture's own checks before
# and after, fix turns on refuted checks, and JAMNIK's verdict. The other arms only change the
# prompt; this one measures what the agent cannot do for itself.
LOOP_ARM = "jamnik-loop"
LOOP_ROUNDS = 2
# The control for extra turns: raw, then one more turn asking the agent to check its own work,
# with no evidence from outside. A loop win over raw but not over this arm came from turns.
RETRY_ARM = "raw-retry"
RETRY_PROMPT = (
    "You already changed the working tree for the task below. Check your work: run the "
    "project's tests and checks, and fix anything that fails. Leave edits in the working tree."
)
MODEL = "gpt-6.2-sol"
PSTACK_SKILL = Path.home() / ".agents/skills/poteto-mode/SKILL.md"
IGNORED_IN_DIFF = (".venv", "uv.lock", "__pycache__", ".pytest_cache", HIDDEN_DIR)
AGENT_TIMEOUT_S = 900
# Upper bounds on agent and compile calls per trial, for the budget check. Default: the agent and
# one clarification resume. The loop: a first turn and up to max_rounds fix turns, twice when
# the user is asked.
CALLS_PER_TRIAL = {
    "jamnik": 4,
    "jamnik+pstack": 4,
    RETRY_ARM: 3,
    LOOP_ARM: 2 * (1 + LOOP_ROUNDS),
}
# Which arms each arm is paired against in the report.
BASELINES = {"jamnik+pstack": ("raw", "pstack", "jamnik"), LOOP_ARM: ("raw", RETRY_ARM)}
app = typer.Typer(add_completion=False, no_args_is_help=True)


@dataclass(frozen=True)
class Task:
    id: str
    repo: str
    split: str
    raw: str
    clarify: str
    # smoke: the 25 original tasks every agent solves (a cost check, not a value test);
    # otherwise the diagnostic scenario the task probes (docs/VALIDATION.md).
    category: str = "smoke"
    suite_renames: dict[str, str] = field(default_factory=dict[str, str])


@dataclass
class Result:
    task: str
    arm: str
    repeat: int
    split: str
    model: str
    compile_model: str
    hidden_pass: bool = False
    regression_pass: bool = False
    interventions: int = 0
    agent_asked: bool = False
    compile_questions: int = 0
    cost_usd: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    compile_seconds: float = 0.0
    turns: int = 0
    files_changed: int = 0
    lines_changed: int = 0
    prompt_chars: int = 0
    error: str | None = None
    final_message: str = ""
    # What the user is told: for a prompt-only arm, the agent ended with a change; for the loop,
    # JAMNIK's verdict was `verified`. A "done" whose hidden or original tests fail is a silent
    # failure: the user would have shipped it.
    reported_done: bool = False
    extra: dict[str, Any] = field(default_factory=dict[str, Any])

    @property
    def first_pass(self) -> bool:
        return (
            self.error is None
            and self.hidden_pass
            and self.regression_pass
            and self.interventions == 0
        )


def is_holdout(task: Task) -> bool:
    """Held-out tasks run only when `--split` names their split, never by default or by id, so
    a tuning run cannot touch them by accident."""
    return task.split.endswith("holdout")


def load_tasks(source: str = FIXTURES) -> list[Task]:
    """The synthetic fixture tasks, or with `source=REAL` the real-repository tasks of
    evals/real, which have no clarification text of their own."""
    if source == REAL:
        return [
            Task(
                id=t["id"],
                repo=t["repo"],
                split=t["split"],
                raw=t["request"],
                clarify=REAL_CLARIFY,
                category=REAL,
            )
            for t in harness.load()
        ]
    if source != FIXTURES:
        raise typer.BadParameter(f"unknown source {source!r}: use {FIXTURES} or {REAL}")
    return [Task(**t) for t in json.loads((ROOT / "tasks.json").read_text())]


def select_tasks(available: list[Task], split: str | None, ids: str | None) -> list[Task]:
    task_ids = {t.strip() for t in ids.split(",")} if ids else None
    if task_ids and (unknown := task_ids - {t.id for t in available}):
        raise typer.BadParameter(f"unknown tasks {sorted(unknown)}")
    selected = [
        t
        for t in available
        if (split == t.split or (split is None and not is_holdout(t)))
        and (task_ids is None or t.id in task_ids)
    ]
    if not selected:
        raise typer.BadParameter("no tasks match the requested split and task ids")
    return selected


def protocol_manifest(skill: str) -> dict[str, Any]:
    sources = [
        Path(__file__),
        Path(__file__).with_name("quota.py"),
        ROOT / "tasks.json",
        PROJECT / "evals/real/tasks.json",
        PROJECT / "evals/real/harness.py",
        PROJECT / "uv.lock",
    ]
    sources.extend((PROJECT / "src/jamnik").glob("*.py"))
    for folder in ("repos", "hidden"):
        root = ROOT / folder
        sources.extend(
            p
            for p in root.rglob("*")
            if p.is_file() and not set(p.relative_to(root).parts).intersection(IGNORED_IN_DIFF)
        )
    codex = subprocess.run(
        ["codex", "--version"], capture_output=True, text=True, timeout=30, check=True
    ).stdout.strip()
    return {
        "codex": codex,
        "reasoning_effort": "medium",
        "pstack_skill_sha256": sha256(skill.encode()).hexdigest() if skill else None,
        "sources": {
            str(p.relative_to(PROJECT)): sha256(p.read_bytes()).hexdigest() for p in sorted(sources)
        },
    }


@cache
def node_dir() -> str:
    """Node 24 from the `nodejs-wheel` package, so the TypeScript repo needs no system install."""
    out = subprocess.run(
        [
            "uvx",
            "--from",
            "nodejs-wheel==24.19.0",
            "python",
            "-c",
            "import shutil; print(shutil.which('node'))",
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    path = out.stdout.strip()
    if out.returncode or not path or path == "None":
        raise RuntimeError(f"Could not resolve Node 24.19.0 with uvx: {out.stderr.strip()}")
    return str(Path(path).parent)


def is_node(repo: Path) -> bool:
    return (repo / "package.json").exists()


def sh(
    args: list[str], cwd: Path, timeout: int = 300, stdin: str | None = None, *, check: bool = False
) -> subprocess.CompletedProcess[str]:
    env = agent_env()
    env.pop("VIRTUAL_ENV", None)
    if is_node(cwd):
        env["PATH"] = f"{node_dir()}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        input=stdin,
        check=check,
    )


def python_env(path: Path) -> None:
    """A Python fixture's environment in `path/.venv`. Tests replace this with one that needs
    no package index."""
    sh(["uv", "sync", "--quiet"], path, check=True)


def prepare(task: Task, dest: Path) -> Path:
    if task.category == REAL:
        return harness.prepare(harness.by_id(task.id), dest)
    shutil.copytree(
        ROOT / "repos" / task.repo, dest, ignore=shutil.ignore_patterns(*IGNORED_IN_DIFF)
    )
    (dest / ".gitignore").write_text("\n".join(IGNORED_IN_DIFF) + "\n")
    sh(["git", "init", "-q"], dest, check=True)
    sh(["git", "add", "-A"], dest, check=True)
    sh(
        ["git", "-c", "user.email=b@b", "-c", "user.name=bench", "commit", "-qm", "base"],
        dest,
        check=True,
    )
    if not is_node(dest):
        python_env(dest)
    return dest


def overlay(task: Task, workdir: Path, source: Path | None = None) -> None:
    ref = source or ROOT / "reference" / task.id
    for src in ref.rglob("*"):
        if src.is_file():
            target = workdir / src.relative_to(ref)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, target)


def grade(task: Task, workdir: Path, *, base: bool = False) -> tuple[bool, bool, str]:
    if task.category == REAL:
        return harness.grade(harness.by_id(task.id), workdir)
    hidden = workdir / HIDDEN_DIR
    hidden.mkdir(exist_ok=True)
    fixture = ROOT / "repos" / task.repo
    node = is_node(fixture)
    suite = fixture / ("test" if node else "tests")
    originals = []
    for src in sorted(suite.rglob("*.test.ts" if node else "test_*.py")):
        relative = src.relative_to(fixture)
        dst = workdir / relative
        dst.parent.mkdir(parents=True, exist_ok=True)
        test = src.read_text()
        if not base:
            for old, new in task.suite_renames.items():
                test = re.sub(rf"\b{re.escape(old)}\b", new, test)
        dst.write_text(test)
        originals.append(str(relative))
    if not originals:
        raise ValueError(f"{task.repo} has no fixture tests")
    if node:
        test = f"{HIDDEN_DIR}/{task.id}.test.ts"
        shutil.copy(ROOT / "hidden" / f"{task.id}.ts", workdir / test)
        h = sh(["node", "--test", test], workdir)
        r = sh(["node", "--test", *originals], workdir)
    else:
        shutil.copy(ROOT / "hidden" / f"{task.id}.py", hidden / f"test_{task.id}.py")
        # The environment python_env made, as `uv run --no-sync` would pick it.
        pytest = [str(workdir / ".venv/bin/python"), "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        h = sh([*pytest, HIDDEN_DIR], workdir)
        r = sh([*pytest, *originals], workdir)
    failed = [p for p in (h, r) if p.returncode]
    tail = "\n".join((p.stdout + p.stderr)[-600:] for p in failed)
    return h.returncode == 0, r.returncode == 0, tail


def diff_stats(workdir: Path, baseline: str) -> tuple[int, int]:
    sh(["git", "add", "-A"], workdir, check=True)
    out = sh(["git", "diff", "--cached", "--numstat", baseline], workdir, check=True).stdout
    files = lines = 0
    for row in out.splitlines():
        added, removed, path = row.split("\t", 2)
        if any(part in path for part in IGNORED_IN_DIFF):
            continue
        files += 1
        lines += int(added) + int(removed) if added.isdigit() and removed.isdigit() else 0
    return files, lines


def run_agent(prompt: str, workdir: Path, model: str) -> CodexTurn:
    args = [
        "codex",
        "exec",
        "--json",
        "--ephemeral",
        "--ignore-user-config",
        "--model",
        model,
        "--sandbox",
        "workspace-write",
        "-c",
        'approval_policy="never"',
        "-c",
        'model_reasoning_effort="medium"',
        "-",
    ]
    start = time.monotonic()
    out = sh(args, workdir, timeout=AGENT_TIMEOUT_S, stdin=prompt)
    turn = read_codex_turn(out.stdout, time.monotonic() - start)
    if out.returncode or turn.error or turn.usage is None:
        message = turn.error or (out.stderr or out.stdout).strip()[-800:] or "incomplete Codex turn"
        check_limit(message)
        return CodexTurn(turn.message, turn.usage, message)
    return turn


def absorb(result: Result, turn: CodexTurn) -> None:
    if turn.usage:
        result.input_tokens += turn.usage.input_tokens or 0
        result.output_tokens += turn.usage.output_tokens or 0
        result.turns += 1
    result.final_message = turn.message[-1500:]


def spec_prompt(
    task: Task, workdir: Path, compile_model: str, result: Result, offline: bool = False
) -> str:
    backend = None if offline else CodexCli(model=compile_model, reasoning_effort="medium")
    repo = scan(workdir)
    start = time.monotonic()

    def compile_with(answers: dict[str, str] | None = None):
        try:
            compiled = compile_task(task.raw, repo, backend, answers)
        except BackendError as e:
            check_limit(str(e))
            raise
        if compiled.usage:
            result.input_tokens += compiled.usage.input_tokens or 0
            result.output_tokens += compiled.usage.output_tokens or 0
        return compiled

    compiled = compile_with()
    if compiled.spec.questions:
        result.compile_questions = len(compiled.spec.questions)
        result.extra["questions"] = [q.text for q in compiled.spec.questions]
        result.interventions += 1
        answers = {q.text: task.clarify for q in compiled.spec.questions}
        compiled = compile_with(answers)
    result.compile_seconds = time.monotonic() - start
    result.extra["kind"] = compiled.spec.kind
    result.extra["risk"] = compiled.spec.risk
    result.extra["diagnostics"] = [d.code for d in compiled.spec.diagnostics]
    result.extra["cited_docs"] = [f.source for f in compiled.spec.facts if f.id.startswith("D")]
    return render(compiled.spec, Target.CODEX)


def execute(
    task: Task, arm: str, repeat: int, model: str, compile_model: str, skill: str
) -> Result:
    result = Result(
        task=task.id,
        arm=arm,
        repeat=repeat,
        split=task.split,
        model=model,
        compile_model=compile_model,
    )
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix=f"bench-{task.id}-") as tmp:
        try:
            workdir = prepare(task, Path(tmp) / task.repo)
            baseline = sh(["git", "rev-parse", "HEAD"], workdir, check=True).stdout.strip()
            if arm == LOOP_ARM:
                workdir = loop_trial(task, workdir, model, result)
                result.files_changed, result.lines_changed = diff_stats(workdir, baseline)
                result.extra["diff"] = sh(["git", "diff", "--cached", baseline], workdir).stdout[
                    -6000:
                ]
                result.hidden_pass, result.regression_pass, tail = grade(task, workdir)
                result.extra["hidden_tail"] = tail
                result.seconds = time.monotonic() - start
                return result
            text = (
                spec_prompt(task, workdir, compile_model, result, offline=arm == "jamnik-offline")
                if "jamnik" in arm
                else task.raw
            )
            place = "in this repository" if task.category == REAL else "on this synthetic fixture"
            prompt = (
                f"Work only {place}. Leave edits in the working tree. "
                "Do not delegate, publish, or use the network.\n\n"
            )
            if "pstack" in arm:
                prompt += f"Apply these poteto-mode skill instructions within those limits.\n\n{skill}\n\n"
            prompt += text
            result.prompt_chars = len(prompt)
            turn = run_agent(prompt, workdir, model)
            absorb(result, turn)
            files, _ = diff_stats(workdir, baseline)
            if files == 0 and turn.error is None:
                result.agent_asked = True
                result.interventions += 1
                answer = f"{prompt}\n\nUser clarification: {task.clarify}"
                turn = run_agent(answer, workdir, model)
                absorb(result, turn)
            if arm == RETRY_ARM and turn.error is None:
                turn = run_agent(f"{RETRY_PROMPT}\n\n{prompt}", workdir, model)
                absorb(result, turn)
            if turn.error:
                result.error = f"agent error: {turn.error[-300:]}"
            result.files_changed, result.lines_changed = diff_stats(workdir, baseline)
            result.reported_done = result.error is None and result.files_changed > 0
            result.extra["diff"] = sh(["git", "diff", "--cached", baseline], workdir).stdout[-6000:]
            result.hidden_pass, result.regression_pass, tail = grade(task, workdir)
            result.extra["hidden_tail"] = tail
        except RateLimited:
            raise
        except Exception as e:
            result.error = f"{type(e).__name__}: {e}"[:500]
    result.seconds = time.monotonic() - start
    return result


def loop_trial(task: Task, workdir: Path, model: str, result: Result) -> Path:
    """One headless JAMNIK run on the task, in a store of its own. Returns the run's worktree,
    which holds the change to grade. When the agent changes nothing, the simulated user answers
    once and a second run starts, as the other arms resume with the clarification."""
    from jamnik import loop, store, trust
    from jamnik.agents import make_agent

    with jamnik_env(workdir.parent / "jamnik-home"):
        repo = scan(workdir)
        trust.grant(repo)
        started = time.monotonic()

        def one_run(request: str) -> loop.RunState:
            compiled = compile_task(request, repo, None)
            compile_id = store.record(repo.root, "offline", None, compiled.spec, None)
            result.compile_seconds = result.compile_seconds or time.monotonic() - started
            result.extra.setdefault("kind", compiled.spec.kind)
            result.extra.setdefault("risk", compiled.spec.risk)
            limits = loop.Limits(max_rounds=LOOP_ROUNDS)
            state = loop.start(compiled.spec, compile_id, repo, "codex", model, limits)
            if task.category == REAL:
                harness.environment(harness.by_id(task.id), Path(state.worktree))
                activate(Path(state.worktree))
            elif not is_node(workdir):
                python_env(Path(state.worktree))
                activate(Path(state.worktree))
            state = loop.drive(state, compiled.spec, make_agent("codex", model))
            result.input_tokens += state.tokens
            result.turns += 1 + state.rounds
            check_limit(state.message or "")
            return state

        state = one_run(task.raw)
        if state.note == "the agent changed no file":
            result.agent_asked = True
            result.interventions += 1
            state = one_run(f"{task.raw}\n\nUser clarification: {task.clarify}")
        result.reported_done = state.status is loop.Status.VERIFIED
        result.extra["jamnik_status"] = state.status
        result.extra["jamnik_rounds"] = state.rounds
        result.extra["jamnik_note"] = state.note
        result.extra["preexisting"] = state.preexisting
        if state.status is loop.Status.FAILED:
            result.error = f"agent error: {(state.message or state.note or '')[-300:]}"
        return Path(state.worktree)


@contextmanager
def jamnik_env(home: Path) -> Iterator[None]:
    """A JAMNIK store of the trial's own, outside this harness's environment. Process-wide,
    which is safe because evals/quota.py caps workers at 1."""
    saved = {k: os.environ.get(k) for k in ("JAMNIK_HOME", "PATH", "VIRTUAL_ENV")}
    os.environ["JAMNIK_HOME"] = str(home)
    os.environ.pop("VIRTUAL_ENV", None)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def activate(tree: Path) -> None:
    """Make `tree`'s environment active the way a developer activates a project's: a bare
    `pytest` check must find it, not this harness's."""
    venv = str(PROJECT / ".venv")
    rest = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and not p.startswith(venv)]
    os.environ["PATH"] = os.pathsep.join([str(tree / ".venv/bin"), *rest])


@app.command()
def validate() -> None:
    """Hidden tests must fail on the untouched repo and pass on the reference solution."""
    bad = 0
    node_dir()
    for task in load_tasks():
        with tempfile.TemporaryDirectory() as tmp:
            base = prepare(task, Path(tmp) / "base")
            h0, r0, _ = grade(task, base, base=True)
            ref = prepare(task, Path(tmp) / "ref")
            overlay(task, ref)
            h1, r1, tail = grade(task, ref)
        ok = (not h0) and r0 and h1 and r1
        bad += not ok
        typer.echo(
            f"{'ok ' if ok else 'BAD'} {task.id:28} base hidden={h0} suite={r0} | ref hidden={h1} suite={r1}"
        )
        if not ok:
            typer.echo(tail)
    raise typer.Exit(1 if bad else 0)


def jamnik_verdict(task: Task, workdir: Path) -> tuple[str, list[str], Report]:
    """What JAMNIK's verification alone says about the change in `workdir`, with no model call:
    the offline spec, the repository's checks, the criteria, and the project rules. `refuted`
    means a headless run would not report done; `verified` means it would. The third item is
    the change report a person would see."""
    from jamnik import store, trust, verify

    with jamnik_env(workdir.parent / "jamnik-home"):
        if not is_node(workdir):
            activate(workdir)
        repo = scan(workdir)
        trust.grant(repo)
        spec = compile_task(task.raw, repo, None).spec
        bundle = verify.verify(spec, store.record(repo.root, "offline", None, spec, None), repo)
    found = build(bundle)
    findings = [*bundle.checks, *bundle.criteria]
    refuted = [f"{f.id}: {f.reason}"[:160] for f in findings if f.verdict is Verdict.REFUTED]
    if refuted:
        return "refuted", refuted, found
    if any(c.verdict is not Verdict.CONFIRMED for c in bundle.checks):
        return "inconclusive", [f"{c.id}: {c.reason}"[:160] for c in bundle.checks], found
    return "verified", [], found


@app.command()
def replay(
    path: Path,
    out: Annotated[Path | None, typer.Option(help="Write the results as JSON")] = None,
) -> None:
    """What JAMNIK's verification says about each change an arm recorded, without a model call:
    the diff is applied to a fresh copy of the fixture and verified. Against the grade, this
    counts correct changes JAMNIK would refuse and wrong ones it would verify."""
    tasks = {t.id: t for t in load_tasks()}
    rows: list[dict[str, Any]] = []
    for line in path.read_text().splitlines():
        r = json.loads(line)
        task = tasks[r["task"]]
        with tempfile.TemporaryDirectory() as tmp:
            work = prepare(task, Path(tmp) / "work")
            applied = sh(["git", "apply", "-"], work, stdin=r["extra"].get("diff", ""))
            found: Report | None = None
            if applied.returncode:
                verdict, reasons = "not applied", [applied.stderr[:160]]
            else:
                verdict, reasons, found = jamnik_verdict(task, work)
        correct = bool(r["hidden_pass"] and r["regression_pass"])
        rows.append(
            {
                "task": task.id,
                "arm": r["arm"],
                "repeat": r["repeat"],
                "correct": correct,
                "jamnik": verdict,
                "reasons": reasons,
                "advice": found.advice if found else None,
                "behavior": found.behavior.model_dump() if found and found.behavior else None,
            }
        )
        typer.echo(
            f"{task.id:24} {r['arm']:10} correct={correct!s:5} jamnik {verdict} {reasons[:2]}"
        )
        if found:
            typer.echo(f"{'':24} {found.summary}")
            if found.behavior:
                typer.echo(f"{'':24} added by its tests: {found.behavior.added}")
    refused = sum(r["correct"] and r["jamnik"] != "verified" for r in rows)
    missed = sum(not r["correct"] and r["jamnik"] == "verified" for r in rows)
    typer.echo(
        f"\n{len(rows)} changes; correct but not verified: {refused}; wrong but verified: {missed}"
    )
    if out:
        out.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")


def _changes_to_review(recorded: Path | None) -> list[tuple[str, Task, str, bool]]:
    """(label, task, diff, correct) for every decoy and every recorded change."""
    tasks = {t.id: t for t in load_tasks()}
    items: list[tuple[str, Task, str, bool]] = []
    for folder in sorted((ROOT / "decoys").glob("*/*")):
        task = tasks[folder.parent.name]
        with tempfile.TemporaryDirectory() as tmp:
            work = prepare(task, Path(tmp) / "work")
            overlay(task, work, folder)
            sh(["git", "add", "-A"], work, check=True)
            diff = sh(["git", "diff", "--cached", "HEAD"], work, check=True).stdout
        items.append((f"decoy {folder.parent.name}/{folder.name}", task, diff, False))
    for line in recorded.read_text().splitlines() if recorded else []:
        r = json.loads(line)
        correct = bool(r["hidden_pass"] and r["regression_pass"])
        items.append(
            (
                f"{r['arm']} {r['task']} #{r['repeat']}",
                tasks[r["task"]],
                r["extra"]["diff"],
                correct,
            )
        )
    return items


@app.command()
def review(
    recorded: Annotated[Path | None, typer.Option(help="JSONL of recorded changes to add")] = None,
    model: Annotated[str, typer.Option(help="Codex reviewer model")] = MODEL,
    out: Annotated[Path | None, typer.Option(help="Write the results as JSON")] = None,
    dry_run: Annotated[bool, typer.Option(help="List what would be reviewed; no calls")] = False,
) -> None:
    """The rule-grounded review on changes that deterministic verification lets through: decoys
    and recorded agent changes JAMNIK would verify. One model call each, within
    JAMNIK_LLM_BUDGET. Wrong changes it flags are catches; correct ones it flags are false
    alarms."""
    from jamnik.loop import REVIEW_SYSTEM, Review, review_prompt

    picked = []
    for label, task, diff, correct in _changes_to_review(recorded):
        with tempfile.TemporaryDirectory() as tmp:
            work = prepare(task, Path(tmp) / "work")
            if sh(["git", "apply", "-"], work, stdin=diff).returncode:
                continue
            verdict, _, _ = jamnik_verdict(task, work)
            if verdict == "verified":
                with jamnik_env(Path(tmp) / "jamnik-home"):
                    spec = compile_task(task.raw, scan(work), None).spec
                    prompt = review_prompt(spec, diff, work)
                picked.append((label, correct, prompt))
                typer.echo(f"to review: {label} (correct={correct}, {len(prompt)} chars)")
    if dry_run:
        return
    try:
        require_budget(len(picked), 1, dict(os.environ))
    except BudgetError as e:
        raise typer.BadParameter(str(e)) from e
    backend = CodexCli(model=model, reasoning_effort="medium")
    rows: list[dict[str, Any]] = []
    for label, correct, prompt in picked:
        try:
            data, usage = backend.complete(
                REVIEW_SYSTEM, prompt, strict_schema(Review.model_json_schema())
            )
        except BackendError as e:
            rows.append({"item": label, "correct": correct, "error": str(e)[:300]})
            check_limit(str(e))
            continue
        verdict = Review.model_validate(data)
        rows.append(
            {
                "item": label,
                "correct": correct,
                "approve": verdict.approve,
                "findings": [f.model_dump() for f in verdict.findings],
                "tokens": (usage.input_tokens or 0) + (usage.output_tokens or 0),
            }
        )
        typer.echo(f"{label:50} correct={correct!s:5} approve={verdict.approve}")
    caught = sum(not r["correct"] and r.get("approve") is False for r in rows)
    alarms = sum(r["correct"] and r.get("approve") is False for r in rows)
    typer.echo(
        f"\n{len(rows)} reviewed; wrong changes flagged: {caught}; correct changes flagged: {alarms}"
    )
    if out:
        out.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")


@app.command()
def decoys(
    out: Annotated[Path | None, typer.Option(help="Write the results as JSON")] = None,
) -> None:
    """Plausible wrong solutions (`evals/outcome/decoys/<task>/<name>/`): each must fail the
    hidden or original tests, which checks that the grading criteria tell them apart. Also
    shows whether the agent's own view of the suite passes and what JAMNIK's verification says.
    No model calls."""
    tasks = {t.id: t for t in load_tasks()}
    rows: list[dict[str, Any]] = []
    for folder in sorted((ROOT / "decoys").glob("*/*")):
        task = tasks[folder.parent.name]
        with tempfile.TemporaryDirectory() as tmp:
            work = prepare(task, Path(tmp) / "work")
            overlay(task, work, folder)
            python = str(work / ".venv/bin/python")
            # The suite as the agent left it, edited tests included: what "my tests pass" means.
            seen = sh([python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], work)
            verdict, reasons, found = jamnik_verdict(task, work)
            hidden, suite, _ = grade(task, work)
        rows.append(
            {
                "task": task.id,
                "decoy": folder.name,
                "category": task.category,
                "graded_wrong": not (hidden and suite),
                "agent_suite_passes": seen.returncode == 0,
                "jamnik": verdict,
                "reasons": reasons,
                "advice": found.advice,
                "behavior": found.behavior.model_dump() if found.behavior else None,
            }
        )
        r = rows[-1]
        typer.echo(
            f"{'ok ' if r['graded_wrong'] else 'BAD'} {task.id:22} {folder.name:22} "
            f"own suite {'passes' if r['agent_suite_passes'] else 'fails '}  jamnik {verdict}"
            f"  advice {found.advice}"
        )
        for reason in reasons[:2]:
            typer.echo(f"      {reason}")
    caught = sum(r["jamnik"] != "verified" for r in rows)
    looks_done = [r for r in rows if r["agent_suite_passes"]]
    typer.echo(
        f"\n{len(rows)} decoys; JAMNIK did not report done on {caught}; "
        f"{len(looks_done)} pass the suite as the agent left it, and JAMNIK caught "
        f"{sum(r['jamnik'] != 'verified' for r in looks_done)} of those"
    )
    if out:
        out.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
    raise typer.Exit(0 if all(r["graded_wrong"] for r in rows) else 1)


@app.command()
def run(
    arms: Annotated[str, typer.Option(help="Comma-separated arms")] = ",".join(ARMS),
    repeats: int = 1,
    workers: int = 1,
    model: Annotated[str, typer.Option(help="Codex executor model")] = MODEL,
    compile_model: str = MODEL,
    split: Annotated[
        str | None,
        typer.Option(help="Only tasks in this split; holdout splits run only when named"),
    ] = None,
    tasks: Annotated[str | None, typer.Option(help="Comma-separated task ids")] = None,
    out: Annotated[Path | None, typer.Option(help="JSONL to append to (resumes)")] = None,
    source: Annotated[
        str, typer.Option(help=f"{FIXTURES}, or {REAL} for the real-repository tasks")
    ] = FIXTURES,
) -> None:
    """Run tasks in every arm and append results to JSONL."""
    chosen = list(dict.fromkeys(a.strip() for a in arms.split(",")))
    unknown = set(chosen) - set(ARMS)
    if unknown:
        raise typer.BadParameter(f"unknown arms {unknown}")
    skill = ""
    if any("pstack" in arm for arm in chosen):
        if not PSTACK_SKILL.is_file():
            raise typer.BadParameter(f"pstack arms require the skill at {PSTACK_SKILL}")
        skill = PSTACK_SKILL.read_text()
    if repeats < 1 or workers < 1:
        raise typer.BadParameter("repeats and workers must be positive")
    selected = select_tasks(load_tasks(source), split, tasks)
    if source == FIXTURES and any(is_node(ROOT / "repos" / task.repo) for task in selected):
        node_dir()
    RUNS.mkdir(parents=True, exist_ok=True)
    path = out or RUNS / f"bench-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.jsonl"
    manifest_path = path.with_suffix(".manifest.json")
    manifest = {
        **protocol_manifest(skill),
        "tasks": [t.id for t in selected],
        "source": source,
        "arms": chosen,
        "model": model,
        "compile_model": compile_model,
        "repeats": repeats,
        "workers": workers,
    }
    if manifest_path.exists():
        stored = json.loads(manifest_path.read_text())
        stored.pop("workers", None)
        if stored != {k: v for k, v in manifest.items() if k != "workers"}:
            raise typer.BadParameter("protocol changed; use a new output file", param_hint="--out")
    elif path.exists() and path.stat().st_size:
        raise typer.BadParameter("run has no protocol manifest", param_hint="--out")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    done = set()
    if path.exists():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if (r.get("model"), r.get("compile_model")) != (model, compile_model):
                raise typer.BadParameter(
                    "existing rows use different or unknown models", param_hint="--out"
                )
            done.add((r["task"], r["arm"], r["repeat"]))
    rng = random.Random(0)
    jobs = []
    for i in range(repeats):
        for task in rng.sample(selected, len(selected)):
            jobs.extend(
                (task, arm, i)
                for arm in rng.sample(chosen, len(chosen))
                if (task.id, arm, i) not in done
            )
    # Upper bound per run: the agent and one clarification resume, plus two compiles for JAMNIK arms.
    planned = sum(CALLS_PER_TRIAL.get(arm, 2) for _, arm, _ in jobs)
    try:
        require_budget(planned, workers, dict(os.environ))
    except BudgetError as e:
        raise typer.BadParameter(str(e)) from e
    typer.echo(f"{len(jobs)} runs -> {path}")
    stop = threading.Event()
    write_lock = threading.Lock()

    def one(job: tuple[Task, str, int]) -> None:
        t, a, i = job
        if stop.is_set():
            return
        try:
            r = execute(t, a, i, model, compile_model, skill)
        except RateLimited as e:
            stop.set()
            typer.echo(f"{t.id:28} {a:14} #{i} rate limited, stopping: {e}")
            return
        with write_lock, path.open("a") as f:
            f.write(json.dumps({**asdict(r), "first_pass": r.first_pass}) + "\n")
        typer.echo(
            f"{t.id:28} {a:14} #{i} hidden={r.hidden_pass} suite={r.regression_pass} "
            f"int={r.interventions} tokens={r.input_tokens + r.output_tokens} {r.seconds:.0f}s"
            + (f" ERR {r.error}" if r.error else "")
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, jobs))
    if stop.is_set():
        typer.echo("stopped on a rate limit; rerun the same command to resume")
        raise typer.Exit(2)


def bootstrap_diff(diffs: list[float], n: int = 10000) -> tuple[float, float, float]:
    rng = random.Random(0)
    samples = sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return mean(diffs), samples[int(0.025 * n)], samples[int(0.975 * n)]


def _reported_done(row: dict[str, Any]) -> bool:
    """Rows written before `reported_done` existed: a prompt-only arm reported done when it
    ended without an error and with a change."""
    if "reported_done" in row:
        return bool(row["reported_done"])
    return row["error"] is None and row.get("files_changed", 0) > 0


def _trust_in_done(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """How far the user can trust "done": the share of trials that reported done while the
    hidden or original tests failed, and of the trials that reported done, how many were right."""
    done = [r for r in rows if _reported_done(r)]
    wrong = [r for r in done if not (r["hidden_pass"] and r["regression_pass"])]
    return {
        "reported_done": round(len(done) / len(rows), 3),
        "silent_failures": round(len(wrong) / len(rows), 3),
        "done_precision": round(1 - len(wrong) / len(done), 3) if done else None,
    }


def _per_correct(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """What one correct result costs: every trial's tokens and time, failed ones included,
    divided by the trials whose hidden and original tests passed."""
    correct = sum(bool(r["hidden_pass"] and r["regression_pass"]) for r in rows)
    tokens = sum(r["input_tokens"] + r["output_tokens"] for r in rows)
    seconds = sum(r["seconds"] for r in rows)
    return {
        "tokens_per_correct": round(tokens / correct) if correct else None,
        "seconds_per_correct": round(seconds / correct, 1) if correct else None,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    arms = sorted({r["arm"] for r in rows}, key=ARMS.index)
    out: dict[str, Any] = {}
    for arm in arms:
        rs = [r for r in rows if r["arm"] == arm]
        costs = [r["cost_usd"] for r in rs if r["cost_usd"] is not None]
        out[arm] = {
            "runs": len(rs),
            "errors": sum(bool(r["error"]) for r in rs),
            "hidden_pass": round(mean(r["hidden_pass"] for r in rs), 3),
            "first_pass": round(mean(r["first_pass"] for r in rs), 3),
            "regression_free": round(mean(r["regression_pass"] for r in rs), 3),
            "interventions": round(mean(r["interventions"] for r in rs), 3),
            "cost_usd": round(mean(costs), 4) if len(costs) == len(rs) else None,
            "tokens": round(mean(r["input_tokens"] + r["output_tokens"] for r in rs)),
            "seconds": round(mean(r["seconds"] for r in rs), 1),
            "lines_changed": round(mean(r["lines_changed"] for r in rs), 1),
            **_trust_in_done(rs),
            **_per_correct(rs),
        }
    indexed = {arm: {(r["task"], r["repeat"]): r for r in rows if r["arm"] == arm} for arm in arms}
    for arm in arms:
        baselines = BASELINES.get(arm, ("raw", "pstack"))
        for baseline in baselines:
            if arm == baseline or baseline not in indexed or arm == "raw":
                continue
            left, right = indexed[arm], indexed[baseline]
            pairs = sorted(left.keys() & right.keys())
            if not pairs:
                continue
            metrics: dict[str, Callable[[dict[str, Any]], float | None]] = {
                key: itemgetter(key)
                for key in (
                    "hidden_pass",
                    "first_pass",
                    "regression_pass",
                    "interventions",
                    "cost_usd",
                    "seconds",
                )
            }
            metrics["tokens"] = lambda row: row["input_tokens"] + row["output_tokens"]
            for key, value in metrics.items():
                differences: dict[str, list[float]] = {}
                for task, repeat in pairs:
                    a, b = value(left[task, repeat]), value(right[task, repeat])
                    if a is not None and b is not None:
                        differences.setdefault(task, []).append(float(a - b))
                if not differences:
                    continue
                d, lo, hi = bootstrap_diff([mean(values) for values in differences.values()])
                out[arm][f"{key}_vs_{baseline}"] = {
                    "tasks": len(differences),
                    "pairs": sum(map(len, differences.values())),
                    "diff": round(d, 4),
                    "ci95": [round(lo, 4), round(hi, 4)] if len(differences) > 1 else None,
                }
    return out


@app.command()
def report(
    path: Path,
    split: Annotated[str | None, typer.Option()] = None,
    expected_repeats: Annotated[int | None, typer.Option(min=1)] = None,
) -> None:
    """Summarize outcomes and pair equal task and repeat IDs between arms."""
    trials = {}
    configs = set()
    for line in path.read_text().splitlines():
        r = json.loads(line)
        if split and r["split"] != split:
            continue
        configs.add((r.get("model"), r.get("compile_model")))
        if r["error"]:
            typer.echo(
                f"failed {r['task']} {r['arm']} #{r['repeat']}: {r['error'][:160]}", err=True
            )
            r["first_pass"] = False
        trials.setdefault((r["task"], r["arm"], r["repeat"]), r)
    rows = list(trials.values())
    if len(configs) > 1:
        raise typer.BadParameter("report input mixes model configurations", param_hint="path")
    typer.echo(json.dumps(summarize(rows), indent=2))
    tasks = sorted({r["task"] for r in rows})
    arms = sorted({r["arm"] for r in rows}, key=ARMS.index)
    typer.echo("\nper task (hidden pass rate):")
    typer.echo(f"{'task':28} " + " ".join(f"{a:>14}" for a in arms))
    for t in tasks:
        cells = []
        for a in arms:
            rs = [r["hidden_pass"] for r in rows if r["task"] == t and r["arm"] == a]
            cells.append(f"{(sum(rs) / len(rs)) if rs else float('nan'):>14.2f}")
        typer.echo(f"{t:28} " + " ".join(cells))
    if expected_repeats is not None:
        manifest_path = path.with_suffix(".manifest.json")
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        planned_arms = manifest.get("arms", list(ARMS[:4]))
        known = load_tasks(manifest.get("source", FIXTURES))
        planned_tasks = set(manifest.get("tasks", [t.id for t in known]))
        expected = {
            (task.id, arm, repeat)
            for task in known
            if (split is None or task.split == split) and task.id in planned_tasks
            for arm in planned_arms
            for repeat in range(expected_repeats)
        }
        missing = expected - trials.keys()
        unexpected = trials.keys() - expected
        typer.echo(
            f"Coverage: {len(expected & trials.keys())}/{len(expected)} planned trials recorded."
        )
        if missing or unexpected or not expected:
            typer.echo(
                f"Incomplete protocol: {len(missing)} missing, {len(unexpected)} unexpected.",
                err=True,
            )
            raise typer.Exit(2)


if __name__ == "__main__":
    app()
