"""Measure the compile prompt without calling a model.

    uv run python -m evals.prompt_size
    uv run python -m evals.prompt_size --repo . --request "dodaj timeout do backendu codex"

For every outcome-benchmark task and compiler-eval case, build the exact prompt the
compiler would send and report its estimated tokens per section. The estimate is
`render.estimate_tokens` (about 4 characters per token), so compare runs with each other,
not with provider token counts.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from statistics import mean
from typing import Annotated

import typer

from jamnik.compiler import SYSTEM, build_prompt, compile_task, domain_facts, draft_schema
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import scan

ROOT = Path(__file__).parent
SECTION = re.compile(r"<(\w+)[^>]*>\n(.*?)\n</\1>", re.S)


def copy_repo(src: Path, dest: Path) -> Path:
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".venv", "__pycache__", "uv.lock"))
    for args in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", *args], cwd=dest, check=True, capture_output=True)
    return dest


def measure(raw: str, root: Path) -> dict[str, int]:
    repo = scan(root)
    docs, index = domain_facts(raw, repo)
    prompt = build_prompt(raw, repo, repo.facts(), {}, docs, index)
    sizes: dict[str, int] = {}
    for name, body in SECTION.findall(prompt):
        sizes[name] = sizes.get(name, 0) + estimate_tokens(body)
    sizes["system+schema"] = estimate_tokens(SYSTEM + json.dumps(draft_schema()))
    sizes["total"] = estimate_tokens(prompt) + sizes["system+schema"]
    offline = compile_task(raw, repo, None).spec
    sizes["offline_spec"] = estimate_tokens(render(offline, Target.CLAUDE))
    return sizes


def main(
    out: Annotated[Path | None, typer.Option(help="Write per-request sizes as JSON")] = None,
    repo: Annotated[Path | None, typer.Option(help="Measure --request on this repository")] = None,
    request: Annotated[
        list[str] | None, typer.Option(help="Request to measure (repeatable)")
    ] = None,
) -> None:
    if repo is not None:
        for raw in request or []:
            typer.echo(f"{raw}: {json.dumps(measure(raw, repo))}")
        return
    jobs: list[tuple[str, str, str]] = [
        (t["id"], t["repo"], t["raw"])
        for t in json.loads((ROOT / "outcome" / "tasks.json").read_text())
    ]
    jobs += [
        (c["id"], "<shop fixture>", c["raw"])
        for c in json.loads((ROOT / "compiler" / "cases.json").read_text())
    ]
    rows: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory() as tmp:
        roots: dict[str, Path] = {}
        for _, repo_name, _ in jobs:
            if repo_name not in roots:
                src = (
                    ROOT.parent / "tests" / "fixtures" / "shop"
                    if repo_name == "<shop fixture>"
                    else ROOT / "outcome" / "repos" / repo_name
                )
                roots[repo_name] = copy_repo(
                    src, Path(tmp) / repo_name.strip("<>").replace(" ", "-")
                )
        for job_id, repo_name, raw in jobs:
            rows.append({"id": job_id, "repo": repo_name, **measure(raw, roots[repo_name])})
    keys = sorted(
        {k for r in rows for k in r if k not in ("id", "repo")},
        key=lambda k: (k == "offline_spec", k == "total"),
    )
    typer.echo(f"{'request':28} {'repo':15} " + " ".join(f"{k[:13]:>13}" for k in keys))
    for r in rows:
        typer.echo(
            f"{r['id']!s:28} {r['repo']!s:15} " + " ".join(f"{r.get(k, 0)!s:>13}" for k in keys)
        )
    typer.echo(
        f"{'mean':28} {'':15} "
        + " ".join(f"{mean(int(r.get(k, 0)) for r in rows):>13.0f}" for k in keys)  # type: ignore[arg-type]
    )
    if out:
        out.write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    typer.run(main)
