"""Measure what loading the user's Codex config costs a compile. Two model calls.

    JAMNIK_LLM_BUDGET=2 uv run python -m evals.compile_cost -m gpt-6.2-sol

Compiles one outcome-benchmark request twice with the same prompt: once as shipped
(`--ignore-user-config --ignore-rules`, commit 7df40fe) and once without those two flags,
which is how compiles ran before. Reports the provider's input and output token counts and
the wall time of each call. One call per arm: the numbers are a single observation, not a
distribution.
"""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Annotated, Any

import typer

from evals.prompt_size import copy_repo
from evals.quota import require_budget
from jamnik import backends
from jamnik.backends import CodexCli
from jamnik.compiler import compile_task
from jamnik.repo import scan

ROOT = Path(__file__).parent
ISOLATION = ("--ignore-user-config", "--ignore-rules")


def compile_once(raw: str, repo: Path, model: str | None, isolated: bool) -> dict[str, Any]:
    real_run = backends._run  # pyright: ignore[reportPrivateUsage]

    def run(cmd: list[str], stdin: str, cwd: str) -> str:
        return real_run([c for c in cmd if isolated or c not in ISOLATION], stdin, cwd)

    backends._run = run  # pyright: ignore[reportPrivateUsage]
    start = time.monotonic()
    try:
        compiled = compile_task(raw, scan(repo), CodexCli(model=model, reasoning_effort="medium"))
    finally:
        backends._run = real_run  # pyright: ignore[reportPrivateUsage]
    usage = compiled.usage
    return {
        "isolated": isolated,
        "input_tokens": usage.input_tokens if usage else None,
        "output_tokens": usage.output_tokens if usage else None,
        "seconds": round(time.monotonic() - start, 2),
        "ready": compiled.spec.ready,
    }


def main(
    model: Annotated[str | None, typer.Option("--model", "-m")] = None,
    task: Annotated[str, typer.Option(help="Outcome-benchmark task id")] = "shop_discount_rounding",
    out: Annotated[Path | None, typer.Option(help="Write the results here")] = None,
) -> None:
    import os

    require_budget(2, 1, dict(os.environ))
    tasks = json.loads((ROOT / "outcome" / "tasks.json").read_text())
    spec = next(t for t in tasks if t["id"] == task)
    with tempfile.TemporaryDirectory() as tmp:
        repo = copy_repo(ROOT / "outcome" / "repos" / spec["repo"], Path(tmp) / spec["repo"])
        runs = [compile_once(spec["raw"], repo, model, isolated) for isolated in (False, True)]
    result = {"task": task, "model": model, "effort": "medium", "runs": runs}
    text = json.dumps(result, indent=2)
    if out:
        out.write_text(text + "\n")
    typer.echo(text)


if __name__ == "__main__":
    typer.run(main)
