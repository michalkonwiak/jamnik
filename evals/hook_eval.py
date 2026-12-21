"""Score the Claude Code hook's gate on labeled session prompts. No model calls.

    uv run python -m evals.hook_eval            # tune split
    uv run python -m evals.hook_eval --split holdout

Each prompt goes through `hook.respond` against a copy of the outcome-benchmark shop repository.
A task prompt should get a spec; a follow-up (a command, a question about the work in progress,
an acknowledgement) should not, because the spec costs context on every turn and describes the
wrong task. Reports task recall, follow-up suppression, and the estimated tokens the hook adds
per prompt.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Annotated

import typer

from evals.prompt_size import copy_repo
from jamnik import hook
from jamnik.render import estimate_tokens

ROOT = Path(__file__).parent


def main(
    split: Annotated[str, typer.Option(help="tune or holdout")] = "tune",
    show: Annotated[bool, typer.Option(help="List every prompt")] = False,
) -> None:
    prompts = json.loads((ROOT / "hook" / "prompts.json").read_text())[split]
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["JAMNIK_HOME"] = str(Path(tmp) / "home")
        repo = copy_repo(ROOT / "outcome" / "repos" / "shop", Path(tmp) / "shop")
        rows = []
        for p in prompts:
            out = hook.respond({"prompt": p["prompt"], "cwd": str(repo)})
            text = out["hookSpecificOutput"]["additionalContext"] if out else ""
            rows.append({**p, "injected": bool(out), "tokens": estimate_tokens(text) if out else 0})
    tasks = [r for r in rows if r["label"] == "task"]
    followups = [r for r in rows if r["label"] == "followup"]
    summary = {
        "split": split,
        "prompts": len(rows),
        "task_recall": round(sum(r["injected"] for r in tasks) / len(tasks), 3),
        "followup_suppression": round(
            sum(not r["injected"] for r in followups) / len(followups), 3
        ),
        "tokens_per_prompt": round(sum(r["tokens"] for r in rows) / len(rows), 1),
        "tokens_on_followups": sum(r["tokens"] for r in followups),
    }
    if show:
        for r in rows:
            mark = "spec" if r["injected"] else "    "
            typer.echo(f"{mark} {r['label']:8} {r['tokens']:4} {r['prompt']}")
    typer.echo(json.dumps(summary, indent=2))


if __name__ == "__main__":
    typer.run(main)
