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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from statistics import mean
from typing import Annotated, Any

import typer

from jamnik.backends import INNER_ENV, BackendError, make_backend
from jamnik.compiler import compile_task
from jamnik.render import Target, render
from jamnik.repo import scan

ROOT = Path(__file__).parent / "outcome"
RUNS = ROOT / "runs"
HIDDEN_DIR = ".bench_hidden"
ARMS = ("raw", "jamnik", "pstack", "jamnik+pstack")
ALLOWED_TOOLS = "Read Edit Write Glob Grep TodoWrite Skill Agent"
SANDBOX = json.dumps(
    {
        "sandbox": {
            "enabled": True,
            "autoAllowBashIfSandboxed": True,
            "allowUnsandboxedCommands": False,
            "filesystem": {"allowWrite": [str(Path.home() / d) for d in (".cache/uv", ".npm")]},
        }
    }
)
IGNORED_IN_DIFF = (".venv", "uv.lock", "__pycache__", ".pytest_cache", HIDDEN_DIR)
AGENT_TIMEOUT_S = 900
LIMIT_MARKERS = ("hit your", "rate limit", "usage limit", '"api_error_status":429')


class RateLimited(Exception):
    """The account is out of quota. The run stops and the job is not recorded."""


def check_limit(text: str) -> None:
    flat = text.lower().replace(" ", "")
    if any(m.replace(" ", "") in flat for m in LIMIT_MARKERS):
        raise RateLimited(text[-200:])


app = typer.Typer(add_completion=False, no_args_is_help=True)


@dataclass(frozen=True)
class Task:
    id: str
    repo: str
    split: str
    raw: str
    clarify: str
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
    cost_usd: float = 0.0
    compile_cost_usd: float = 0.0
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
    extra: dict[str, Any] = field(default_factory=dict[str, Any])

    @property
    def first_pass(self) -> bool:
        return self.hidden_pass and self.regression_pass and self.interventions == 0


def load_tasks() -> list[Task]:
    return [Task(**t) for t in json.loads((ROOT / "tasks.json").read_text())]


@cache
def node_dir() -> str | None:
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
    return str(Path(path).parent) if out.returncode == 0 and path != "None" else None


def is_node(repo: Path) -> bool:
    return (repo / "package.json").exists()


def sh(
    args: list[str], cwd: Path, timeout: int = 300, stdin: str | None = None, *, check: bool = False
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, INNER_ENV: "1"}
    env.pop("VIRTUAL_ENV", None)
    if is_node(cwd) and (node := node_dir()):
        env["PATH"] = f"{node}{os.pathsep}{env['PATH']}"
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


def prepare(task: Task, dest: Path) -> Path:
    shutil.copytree(
        ROOT / "repos" / task.repo, dest, ignore=shutil.ignore_patterns(*IGNORED_IN_DIFF)
    )
    (dest / "CLAUDE.md").symlink_to("AGENTS.md")
    (dest / ".gitignore").write_text("\n".join(IGNORED_IN_DIFF) + "\n")
    sh(["git", "init", "-q"], dest, check=True)
    sh(["git", "add", "-A"], dest, check=True)
    sh(
        ["git", "-c", "user.email=b@b", "-c", "user.name=bench", "commit", "-qm", "base"],
        dest,
        check=True,
    )
    if not is_node(dest):
        sh(["uv", "sync", "--quiet"], dest, check=True)
    return dest


def overlay(task: Task, workdir: Path) -> None:
    ref = ROOT / "reference" / task.id
    for src in ref.rglob("*"):
        if src.is_file():
            target = workdir / src.relative_to(ref)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, target)


def grade(task: Task, workdir: Path, *, base: bool = False) -> tuple[bool, bool, str]:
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
        pytest = ["uv", "run", "--no-sync", "pytest", "-q", "-p", "no:cacheprovider"]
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


def run_agent(prompt: str, workdir: Path, model: str, resume: str | None = None) -> dict[str, Any]:
    args = [
        "claude",
        "-p",
        "--output-format",
        "json",
        "--model",
        model,
        "--permission-mode",
        "dontAsk",
        "--allowedTools",
        ALLOWED_TOOLS,
        "--strict-mcp-config",
        "--settings",
        SANDBOX,
        "--max-budget-usd",
        "3",
    ]
    if resume:
        args += ["--resume", resume]
    out = sh(args, workdir, timeout=AGENT_TIMEOUT_S, stdin=prompt)
    try:
        envelope = json.loads(out.stdout)
    except json.JSONDecodeError:
        envelope = {"is_error": True, "result": (out.stdout + out.stderr)[-800:]}
    if out.returncode:
        envelope["is_error"] = True
    if envelope.get("is_error") or envelope.get("api_error_status") == 429:
        check_limit(json.dumps(envelope, separators=(",", ":")))
    return envelope


def absorb(result: Result, envelope: dict[str, Any]) -> None:
    usage = envelope.get("usage") or {}
    result.cost_usd += envelope.get("total_cost_usd") or 0.0
    result.input_tokens += sum(
        usage.get(k) or 0
        for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    )
    result.output_tokens += usage.get("output_tokens") or 0
    result.turns += envelope.get("num_turns") or 0
    result.final_message = str(envelope.get("result") or "")[-1500:]


def spec_prompt(task: Task, workdir: Path, compile_model: str, result: Result) -> str:
    backend = make_backend("claude", compile_model)
    repo = scan(workdir)
    start = time.monotonic()

    def compile_with(answers: dict[str, str] | None = None):
        try:
            compiled = compile_task(task.raw, repo, backend, answers)
        except BackendError as e:
            check_limit(str(e))
            raise
        if compiled.usage:
            result.compile_cost_usd += compiled.usage.cost_usd or 0.0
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
    return render(compiled.spec, Target.CLAUDE)


def execute(task: Task, arm: str, repeat: int, model: str, compile_model: str) -> Result:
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
            text = (
                spec_prompt(task, workdir, compile_model, result) if "jamnik" in arm else task.raw
            )
            prompt = f"/poteto-mode {text}" if "pstack" in arm else text
            result.prompt_chars = len(prompt)
            envelope = run_agent(prompt, workdir, model)
            absorb(result, envelope)
            files, _ = diff_stats(workdir, baseline)
            if files == 0 and envelope.get("session_id") and not envelope.get("is_error"):
                result.agent_asked = True
                result.interventions += 1
                envelope = run_agent(task.clarify, workdir, model, resume=envelope["session_id"])
                absorb(result, envelope)
            if envelope.get("is_error"):
                result.error = f"agent error: {result.final_message[-300:]}"
            result.files_changed, result.lines_changed = diff_stats(workdir, baseline)
            result.extra["diff"] = sh(["git", "diff", "--cached", baseline], workdir).stdout[-6000:]
            result.hidden_pass, result.regression_pass, tail = grade(task, workdir)
            result.extra["hidden_tail"] = tail
        except RateLimited:
            raise
        except Exception as e:
            result.error = f"{type(e).__name__}: {e}"[:500]
    result.cost_usd += result.compile_cost_usd
    result.seconds = time.monotonic() - start
    return result


@app.command()
def validate() -> None:
    """Hidden tests must fail on the untouched repo and pass on the reference solution."""
    bad = 0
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


@app.command()
def run(
    arms: Annotated[str, typer.Option(help="Comma-separated arms")] = ",".join(ARMS),
    repeats: int = 1,
    workers: int = 4,
    model: Annotated[str, typer.Option(help="Executor model")] = "sonnet",
    compile_model: str = "sonnet",
    split: Annotated[str | None, typer.Option(help="Only tasks in this split")] = None,
    tasks: Annotated[str | None, typer.Option(help="Comma-separated task ids")] = None,
    out: Annotated[Path | None, typer.Option(help="JSONL to append to (resumes)")] = None,
) -> None:
    """Run tasks in every arm and append results to JSONL."""
    chosen = list(dict.fromkeys(a.strip() for a in arms.split(",")))
    unknown = set(chosen) - set(ARMS)
    if unknown:
        raise typer.BadParameter(f"unknown arms {unknown}")
    if repeats < 1 or workers < 1:
        raise typer.BadParameter("repeats and workers must be positive")
    task_ids = {t.strip() for t in tasks.split(",")} if tasks else None
    available = load_tasks()
    if task_ids and (unknown_tasks := task_ids - {t.id for t in available}):
        raise typer.BadParameter(f"unknown tasks {sorted(unknown_tasks)}")
    selected = [
        t
        for t in available
        if (split is None or t.split == split) and (task_ids is None or t.id in task_ids)
    ]
    if not selected:
        raise typer.BadParameter("no tasks match the requested split and task ids")
    RUNS.mkdir(parents=True, exist_ok=True)
    path = out or RUNS / f"bench-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.jsonl"
    done = set()
    if path.exists():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if (r.get("model"), r.get("compile_model")) != (model, compile_model):
                raise typer.BadParameter(
                    "existing rows use different or unknown models", param_hint="--out"
                )
            if r["error"]:
                continue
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
    typer.echo(f"{len(jobs)} runs -> {path}")
    stop = threading.Event()
    write_lock = threading.Lock()

    def one(job: tuple[Task, str, int]) -> None:
        t, a, i = job
        if stop.is_set():
            return
        try:
            r = execute(t, a, i, model, compile_model)
        except RateLimited as e:
            stop.set()
            typer.echo(f"{t.id:28} {a:14} #{i} rate limited, stopping: {e}")
            return
        with write_lock, path.open("a") as f:
            f.write(json.dumps({**asdict(r), "first_pass": r.first_pass}) + "\n")
        typer.echo(
            f"{t.id:28} {a:14} #{i} hidden={r.hidden_pass} suite={r.regression_pass} "
            f"int={r.interventions} ${r.cost_usd:.3f} {r.seconds:.0f}s"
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


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    arms = sorted({r["arm"] for r in rows}, key=ARMS.index)
    out: dict[str, Any] = {}
    for arm in arms:
        rs = [r for r in rows if r["arm"] == arm]
        out[arm] = {
            "runs": len(rs),
            "hidden_pass": round(mean(r["hidden_pass"] for r in rs), 3),
            "first_pass": round(mean(r["first_pass"] for r in rs), 3),
            "regression_free": round(mean(r["regression_pass"] for r in rs), 3),
            "interventions": round(mean(r["interventions"] for r in rs), 3),
            "cost_usd": round(mean(r["cost_usd"] for r in rs), 4),
            "tokens": round(mean(r["input_tokens"] + r["output_tokens"] for r in rs)),
            "seconds": round(mean(r["seconds"] for r in rs), 1),
            "lines_changed": round(mean(r["lines_changed"] for r in rs), 1),
        }
    indexed = {arm: {(r["task"], r["repeat"]): r for r in rows if r["arm"] == arm} for arm in arms}
    for arm in arms:
        for baseline in ("raw", "pstack"):
            if arm == baseline or baseline not in indexed or arm == "raw":
                continue
            left, right = indexed[arm], indexed[baseline]
            pairs = sorted(left.keys() & right.keys())
            if not pairs:
                continue
            for key in ("hidden_pass", "first_pass", "cost_usd"):
                differences: dict[str, list[float]] = {}
                for task, repeat in pairs:
                    diff = left[task, repeat][key] - right[task, repeat][key]
                    differences.setdefault(task, []).append(float(diff))
                d, lo, hi = bootstrap_diff([mean(values) for values in differences.values()])
                out[arm][f"{key}_vs_{baseline}"] = {
                    "tasks": len(differences),
                    "pairs": len(pairs),
                    "diff": round(d, 4),
                    "ci95": [round(lo, 4), round(hi, 4)],
                }
    return out


@app.command()
def report(path: Path, split: Annotated[str | None, typer.Option()] = None) -> None:
    """Summarize a run: per-arm rates and paired bootstrap differences against raw."""
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if split:
        rows = [r for r in rows if r["split"] == split]
    errors = [r for r in rows if r["error"]]
    for r in errors:
        typer.echo(f"excluded {r['task']} {r['arm']} #{r['repeat']}: {r['error'][:160]}")
    rows = list({(r["task"], r["arm"], r["repeat"]): r for r in rows if not r["error"]}.values())
    if len({(r.get("model"), r.get("compile_model")) for r in rows}) > 1:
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


if __name__ == "__main__":
    app()
