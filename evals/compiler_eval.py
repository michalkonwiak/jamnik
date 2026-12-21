"""Score the prompt compiler on labeled requests against the shop fixture.

    uv run python -m evals.compiler_eval --backend codex --model gpt-6.2-sol

Every metric is computed from the TaskSpec, never from model self-report. Results go to
evals/results/ as JSON so runs can be compared.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Annotated, Any

import typer

from evals.quota import BudgetError, rate_limited, require_budget
from jamnik.backends import Backend, BackendError, CodexCli, make_backend
from jamnik.compiler import compile_task
from jamnik.ir import Answered, Stated
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import Repo, scan

ROOT = Path(__file__).parent
FIXTURE = ROOT.parent / "tests" / "fixtures" / "shop"


@dataclass
class Score:
    id: str
    kind: str | None
    kind_ok: bool | None
    file_recall: float | None
    extra_files: int
    asked: bool
    ambiguous: bool
    grounded: int
    demoted: int
    tokens: int
    seconds: float
    cost_usd: float | None
    error: str | None = None


def fixture_repo(dest: Path) -> Repo:
    shutil.copytree(FIXTURE, dest)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=dest, check=True, capture_output=True)

    git("init", "-q")
    git("add", "-A")
    git("-c", "user.email=e@e", "-c", "user.name=eval", "commit", "-qm", "fixture")
    return scan(dest)


def score(case: dict[str, Any], repo: Repo, backend: Backend | None) -> Score:
    start = time.monotonic()
    try:
        compiled = compile_task(case["raw"], repo, backend)
    except BackendError as e:
        return Score(
            id=case["id"],
            kind=None,
            kind_ok=None,
            file_recall=None,
            extra_files=0,
            asked=False,
            ambiguous=case["ambiguous"],
            grounded=0,
            demoted=0,
            tokens=0,
            seconds=time.monotonic() - start,
            cost_usd=None,
            error=str(e)[:300],
        )
    spec = compiled.spec
    paths = {f.path for f in spec.files}
    gold = set(case["files"])
    return Score(
        id=case["id"],
        kind=spec.kind,
        kind_ok=None if case["kind"] is None else spec.kind == case["kind"],
        file_recall=len(gold & paths) / len(gold) if gold else None,
        extra_files=len(paths - gold),
        asked=bool(spec.questions),
        ambiguous=case["ambiguous"],
        grounded=sum(
            isinstance(r.origin, Stated | Answered) and r.id != "R0" for r in spec.requirements
        ),
        demoted=sum(d.code in ("J001", "J008") for d in spec.diagnostics),
        tokens=estimate_tokens(render(spec, Target.CLAUDE)),
        seconds=compiled.usage.seconds if compiled.usage else time.monotonic() - start,
        cost_usd=compiled.usage.cost_usd if compiled.usage else (0.0 if backend is None else None),
    )


def summarize(scores: list[Score]) -> dict[str, Any]:
    ok = [s for s in scores if s.error is None]

    def mean(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 3) if xs else None

    kinds = [s.kind_ok for s in ok if s.kind_ok is not None]
    recalls = [s.file_recall for s in ok if s.file_recall is not None]
    tp = sum(s.asked and s.ambiguous for s in ok)
    fp = sum(s.asked and not s.ambiguous for s in ok)
    fn = sum(not s.asked and s.ambiguous for s in ok)
    proposed = sum(s.grounded + s.demoted for s in ok)
    return {
        "cases": len(scores),
        "errors": len(scores) - len(ok),
        "kind_accuracy": mean([float(k) for k in kinds]),
        "file_recall": mean(recalls),
        "extra_files_mean": mean([float(s.extra_files) for s in ok]),
        "question_precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "question_recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "demoted_share": round(sum(s.demoted for s in ok) / proposed, 3) if proposed else None,
        "tokens_mean": mean([float(s.tokens) for s in ok]),
        "seconds_mean": mean([s.seconds for s in ok]),
        "cost_usd_total": (
            round(sum(s.cost_usd or 0 for s in ok), 4)
            if ok and all(s.cost_usd is not None for s in ok)
            else None
        ),
    }


def aggregate(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Mean and range of each metric across repeated runs."""
    out: dict[str, Any] = {}
    for key in runs[0]:
        values = [r[key] for r in runs if r[key] is not None]
        if values and all(isinstance(v, int | float) for v in values):
            out[key] = {
                "mean": round(sum(values) / len(values), 3),
                "min": min(values),
                "max": max(values),
            }
    return out


def main(
    backend: Annotated[str, typer.Option("--backend", "-b")] = "offline",
    model: Annotated[str | None, typer.Option("--model", "-m")] = None,
    repeats: Annotated[
        int, typer.Option("--repeats", "-n", min=1, help="Runs of the whole set")
    ] = 1,
    workers: Annotated[int, typer.Option(min=1)] = 1,
    out: Annotated[Path | None, typer.Option(help="Write or resume this results file")] = None,
    only: Annotated[
        str | None, typer.Option("--cases", help="Comma-separated case ids (default: all)")
    ] = None,
) -> None:
    cases: list[dict[str, Any]] = json.loads((ROOT / "compiler" / "cases.json").read_text())
    if only:
        wanted = [c.strip() for c in only.split(",")]
        if unknown := set(wanted) - {c["id"] for c in cases}:
            raise typer.BadParameter(f"unknown cases {sorted(unknown)}", param_hint="--cases")
        cases = [c for c in cases if c["id"] in wanted]
    settings = {"backend": backend, "model": model, "repeats": repeats, "cases": only}
    seen: dict[tuple[int, str], Score] = {}
    if out and out.exists():
        existing = json.loads(out.read_text())
        if any(existing.get(k) != v for k, v in settings.items()):
            raise typer.BadParameter(
                "results use a different backend, model, or repeat count", param_hint="--out"
            )
        for i, repeat in enumerate(existing["runs"]):
            for record in repeat["cases"]:
                if not record["error"]:
                    row = Score(**record)
                    seen[i, row.id] = row
    stopped = Event()
    with tempfile.TemporaryDirectory() as tmp:
        repo = fixture_repo(Path(tmp) / "shop")
        engine = (
            CodexCli(model=model, reasoning_effort="medium")
            if backend == "codex"
            else make_backend(backend, model)
        )
        jobs = [(i, c) for i in range(repeats) for c in cases if (i, c["id"]) not in seen]
        if engine is not None:
            try:
                require_budget(len(jobs), workers, dict(os.environ))
            except BudgetError as e:
                raise typer.BadParameter(str(e)) from e

        def evaluate(job: tuple[int, dict[str, Any]]) -> tuple[int, Score] | None:
            if stopped.is_set():
                return None
            i, case = job
            row = score(case, repo, engine)
            if row.error and rate_limited(row.error):
                stopped.set()
            return i, row

        with ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(evaluate, jobs):
                if result is not None:
                    i, row = result
                    seen[i, row.id] = row
    runs = [[seen[i, c["id"]] for c in cases if (i, c["id"]) in seen] for i in range(repeats)]
    summaries = [summarize(r) for r in runs]
    for case in cases:
        mine = [seen[i, case["id"]] for i in range(repeats) if (i, case["id"]) in seen]
        typer.echo(
            f"{case['id']:16} kind={','.join(sorted({str(s.kind) for s in mine}))} "
            f"(label {case['kind'] or 'none'}) "
            f"asked={sum(s.asked for s in mine)}/{repeats} (ambiguous={case['ambiguous']}) "
            f"recall={[s.file_recall for s in mine]} demoted={sum(s.demoted for s in mine)}"
            + "".join(f" ERROR {s.error}" for s in mine if s.error)
        )
    result = {
        **settings,
        "complete": sum(not row.error for run in runs for row in run),
        "planned": len(cases) * repeats,
        "summary": aggregate(summaries),
        "runs": [
            {"summary": summ, "cases": [asdict(s) for s in run]}
            for summ, run in zip(summaries, runs, strict=True)
        ],
    }
    typer.echo(json.dumps(result["summary"], indent=2))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = (
        out or ROOT / "results" / f"compiler-{backend}-{model or 'default'}-x{repeats}-{stamp}.json"
    )
    path.write_text(json.dumps(result, indent=2))
    typer.echo(f"wrote {path}")
    if result["complete"] != result["planned"]:
        raise typer.Exit(2)


if __name__ == "__main__":
    typer.run(main)
