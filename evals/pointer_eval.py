"""Score the starting points JAMNIK gives an agent against what real fixes changed. No model.

    uv run python -m evals.pointer_eval

The tasks are the 20 in `evals/real/tasks.json`: requests from real pull requests, with the commit
that answered them. A prompt lists files and, under each, some of its symbols. This asks how often
those are the files and the functions the real fix changed, outside tests and docs, and how many
tokens the list takes. It says nothing about whether an agent then does better.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import tempfile
from pathlib import Path
from statistics import mean
from typing import Any

import typer

from evals.real import harness
from jamnik.compiler import compile_task
from jamnik.ir import Mode
from jamnik.render import estimate_tokens
from jamnik.repo import is_test, scan

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? ")


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout


def changed_lines(clone: Path, base: str, fix: str) -> dict[str, set[int]]:
    """Lines of the old version each hunk touches, by file, source files only."""
    out: dict[str, set[int]] = {}
    path = ""
    for line in _git(clone, "diff", "-U0", "--no-renames", base, fix, "--", "*.py").splitlines():
        if line.startswith("--- "):
            path = line[6:] if line.startswith("--- a/") else ""
        elif (
            path and not is_test(path) and not path.startswith("docs/") and (m := HUNK.match(line))
        ):
            start, length = int(m.group(1)), int(m.group(2) or 1)
            out.setdefault(path, set()).update(range(start, start + max(length, 1)))
    return out


def symbols(text: str, lines: set[int]) -> set[str]:
    """The functions, methods, and classes that hold these lines, innermost first."""
    found: set[str] = set()

    def visit(node: ast.AST, inside: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                first = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                held = {n for n in lines if first <= n <= (child.end_lineno or first)}
                if not held:
                    continue
                before = len(found)
                if isinstance(child, ast.ClassDef):
                    visit(child, child.name)
                if len(found) == before:
                    found.add(child.name)

    visit(ast.parse(text), "")
    return found


def score(task: dict[str, Any], root: Path, clone: Path) -> dict[str, Any]:
    spec = compile_task(task["request"], scan(root), None, mode=Mode.IMPLEMENT).spec
    gold = changed_lines(clone, task["base"], task["fix"])
    shown = {f.path: " ".join(f.outline[:12]) for f in spec.files[:8]}
    names = {
        (path, name)
        for path, lines in gold.items()
        if (root / path).is_file()
        for name in symbols((root / path).read_text(), lines)
    }
    hit = {(p, n) for p, n in names if re.search(rf"\b{re.escape(n)}\b", shown.get(p, ""))}
    text = "\n".join(f"- {f.path}: {f.why}\n" + "\n".join(f.outline[:12]) for f in spec.files[:8])
    return {
        "id": task["id"],
        "files": len(gold.keys() & shown.keys()) / len(gold) if gold else None,
        "symbols": len(hit) / len(names) if names else None,
        "missed": sorted(f"{p}:{n}" for p, n in names - hit),
        "tokens": estimate_tokens(text),
    }


def main(verbose: bool = False) -> None:
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for task in harness.load():
            clone = harness.CACHE / task["repo"]
            if not clone.is_dir():
                typer.echo(
                    f"{task['id']}: no clone of {task['repo']}, run evals.real.harness first"
                )
                continue
            root = Path(tmp).resolve() / task["id"]
            _git(clone, "worktree", "add", "-q", "--detach", str(root), task["base"])
            try:
                rows.append(score(task, root, clone))
            finally:
                _git(clone, "worktree", "remove", "--force", str(root))
    for r in rows:
        if verbose:
            typer.echo(json.dumps(r))
    summary = {
        "tasks": len(rows),
        "file_recall": round(mean(r["files"] for r in rows if r["files"] is not None), 3),
        "symbol_recall": round(mean(r["symbols"] for r in rows if r["symbols"] is not None), 3),
        "tokens": round(mean(r["tokens"] for r in rows)),
    }
    typer.echo(json.dumps(summary))


if __name__ == "__main__":
    typer.run(main)
