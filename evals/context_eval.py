"""Score offline context selection against the outcome benchmark's reference solutions.

    uv run python -m evals.context_eval
    uv run python -m evals.context_eval --out evals/results/context-offline-<date>.json

Every outcome task has a reference solution under `evals/outcome/reference/<task>`; the files
in it are the files a correct change touches. Files the reference adds are not scored: no
search can find a file that does not exist yet. This compiles each task offline (no model) on a
fresh copy of its repository and reports how many of those files the spec lists, per split.
Splits are reported separately because they were not equally blind. The Polish glossary was
tuned on the compiler-eval cases only; the verb-prefix and exact-identifier rules were added
after reading misses from every split, so the 2026-12-21 numbers are in-sample for all of them.
A new task added to tasks.json is the only blind check from now on.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from statistics import mean
from typing import Annotated, Any

import typer

from evals.prompt_size import copy_repo
from jamnik.compiler import compile_task
from jamnik.repo import scan

ROOT = Path(__file__).parent / "outcome"


def gold_files(task_id: str, root: Path) -> tuple[set[str], set[str]]:
    """Files the reference solution changes, split into existing files and new ones. Search
    can only find the first kind, so only those are scored."""
    ref = ROOT / "reference" / task_id
    paths = {p.relative_to(ref).as_posix() for p in ref.rglob("*") if p.is_file()}
    existing = {p for p in paths if (root / p).is_file()}
    return existing, paths - existing


def score(task: dict[str, Any], root: Path) -> dict[str, Any]:
    spec = compile_task(task["raw"], scan(root), None).spec
    listed = [f.path for f in spec.files]
    gold, new = gold_files(task["id"], root)
    ranks = [listed.index(g) + 1 for g in gold if g in listed]
    return {
        "id": task["id"],
        "split": task["split"],
        "kind": spec.kind.value,
        "recall": len(ranks) / len(gold),
        "top1": bool(ranks) and min(ranks) == 1,
        "listed": len(listed),
        "missed": sorted(g for g in gold if g not in listed),
        "new_files": sorted(new),
    }


def main(
    out: Annotated[Path | None, typer.Option(help="Write per-task scores as JSON")] = None,
) -> None:
    tasks = json.loads((ROOT / "tasks.json").read_text())
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        copies: dict[str, Path] = {}
        for task in tasks:
            name = task["repo"]
            if name not in copies:
                copies[name] = copy_repo(ROOT / "repos" / name, Path(tmp) / name)
            rows.append(score(task, copies[name]))
    summary: dict[str, dict[str, float]] = {}
    for split in [*sorted({r["split"] for r in rows}), "all"]:
        group = [r for r in rows if split in ("all", r["split"])]
        summary[split] = {
            "tasks": len(group),
            "recall": round(mean(r["recall"] for r in group), 3),
            "top1": round(mean(r["top1"] for r in group), 3),
            "listed": round(mean(r["listed"] for r in group), 2),
        }
    for r in rows:
        if r["missed"]:
            typer.echo(f"{r['id']} ({r['split']}): missed {', '.join(r['missed'])}")
    typer.echo(json.dumps(summary, indent=2))
    if out:
        out.write_text(json.dumps({"summary": summary, "tasks": rows}, indent=2) + "\n")
        typer.echo(f"wrote {out}")


if __name__ == "__main__":
    typer.run(main)
