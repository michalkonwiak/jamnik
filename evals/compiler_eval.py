"""Score the prompt compiler on labeled requests against the shop fixture.

    uv run python -m evals.compiler_eval --backend claude --model sonnet

Every metric is computed from the TaskSpec, never from model self-report. Results go to
evals/results/ as JSON so runs can be compared.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from jamnik.backends import Backend, BackendError, make_backend
from jamnik.compiler import compile_task
from jamnik.ir import Answered, Stated
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import Repo, scan

ROOT = Path(__file__).parent
FIXTURE = ROOT.parent / "tests" / "fixtures" / "shop"


@dataclass
class Score:
    id: str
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
            case["id"],
            None,
            None,
            0,
            False,
            case["ambiguous"],
            0,
            0,
            0,
            time.monotonic() - start,
            None,
            str(e)[:300],
        )
    spec = compiled.spec
    paths = {f.path for f in spec.files}
    gold = set(case["files"])
    return Score(
        id=case["id"],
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
        cost_usd=compiled.usage.cost_usd if compiled.usage else None,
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
        "cost_usd_total": round(sum(s.cost_usd or 0 for s in ok), 4),
    }


def main(
    backend: Annotated[str, typer.Option("--backend", "-b")] = "offline",
    model: Annotated[str | None, typer.Option("--model", "-m")] = None,
    workers: int = 4,
    out: Annotated[Path | None, typer.Option(help="Write results JSON here")] = None,
) -> None:
    cases: list[dict[str, Any]] = json.loads((ROOT / "compiler" / "cases.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        repo = fixture_repo(Path(tmp) / "shop")
        engine = make_backend(backend, model)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            scores = list(pool.map(lambda c: score(c, repo, engine), cases))
    summary = summarize(scores)
    for s in scores:
        typer.echo(
            f"{s.id:16} kind={s.kind_ok!s:5} recall={s.file_recall!s:5} "
            f"asked={s.asked!s:5}/{s.ambiguous!s:5} demoted={s.demoted} tokens={s.tokens}"
            + (f" ERROR {s.error}" if s.error else "")
        )
    typer.echo(json.dumps(summary, indent=2))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = out or ROOT / "results" / f"compiler-{backend}-{model or 'default'}-{stamp}.json"
    path.write_text(
        json.dumps(
            {
                "backend": backend,
                "model": model,
                "summary": summary,
                "cases": [asdict(s) for s in scores],
            },
            indent=2,
        )
    )
    typer.echo(f"wrote {path}")


if __name__ == "__main__":
    typer.run(main)
