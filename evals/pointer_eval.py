"""Score the starting points JAMNIK gives an agent against what real fixes changed. No model.

    uv run python -m evals.pointer_eval          # the 20 measured tasks
    uv run python -m evals.pointer_eval --dev    # other pull requests, for trying ideas on

The tasks are requests from real pull requests, with the commit that answered them. A prompt lists
files and, under each, some of its functions by line range. For each task this asks:

- `files`, `symbols`: how many of the files and functions the fix changed, outside tests and docs,
  are listed.
- `complete`: whether all of those functions are, so that nothing is left to look for.
- `lines`: how many of the changed lines are inside a listed range.
- `needs`: of the project's own functions that the fixed code calls and that lie elsewhere, how
  many are listed. An agent has to know what they do to write the fix.
- `excess`: the share of the listed lines that are in neither.
- `ranges`, `whole`: tokens to read the listed ranges, and to read the listed files.
- `list`: tokens of the list itself. `ms`: time to make it.

It says nothing about whether an agent then does better: that takes runs with a model.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from statistics import mean, median
from typing import Any

import typer

from evals.real import harness
from jamnik.compiler import compile_task
from jamnik.ir import Mode
from jamnik.render import estimate_tokens
from jamnik.repo import is_test, scan

RANGE = re.compile(r":(\d+)-(\d+)")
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


def defined(root: Path) -> dict[str, list[tuple[str, int, int]]]:
    """Where each function and class of the project is defined, by name; tests and docs aside."""
    out: dict[str, list[tuple[str, int, int]]] = {}
    for path in root.rglob("*.py"):
        name = path.relative_to(root).as_posix()
        if is_test(name) or name.startswith(("docs/", "examples/")):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                out.setdefault(node.name, []).append((name, node.lineno, node.end_lineno or 0))
    return out


def called(clone: Path, fix: str, path: str, wanted: set[str]) -> set[str]:
    """Names the changed functions use once they are fixed."""
    try:
        tree = ast.parse(_git(clone, "show", f"{fix}:{path}"))
    except subprocess.CalledProcessError:
        return set()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name in wanted:
            calls = (n.func for n in ast.walk(node) if isinstance(n, ast.Call))
            found |= {f.id for f in calls if isinstance(f, ast.Name)}
    return found - wanted


def share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def score(task: dict[str, Any], root: Path, clone: Path) -> dict[str, Any]:
    start = time.perf_counter()
    spec = compile_task(task["request"], scan(root), None, mode=Mode.IMPLEMENT).spec
    took = time.perf_counter() - start
    gold = changed_lines(clone, task["base"], task["fix"])
    shown = {f.path: " ".join(f.outline[:12]) for f in spec.files[:10]}
    ranges = {
        path: {n for a, b in RANGE.findall(text) for n in range(int(a), int(b) + 1)}
        for path, text in shown.items()
    }
    texts = {p: (root / p).read_text() for p in gold.keys() | shown.keys() if (root / p).is_file()}
    names = {(p, n) for p, held in gold.items() if p in texts for n in symbols(texts[p], held)}
    hit = {(p, n) for p, n in names if re.search(rf"\b{re.escape(n)}\b", shown.get(p, ""))}
    where = defined(root)
    needed: set[tuple[str, int, int]] = set()
    for path in gold:
        for name in called(clone, task["fix"], path, {n for p, n in names if p == path}):
            if len(places := where.get(name, [])) == 1:  # more than one: which is not known
                needed.add(places[0])
    useful = {(p, n) for p, a, b in needed for n in range(a, b + 1)} | {
        (p, n)
        for p, name in names
        for q, a, b in where.get(name, [])
        if q == p
        for n in range(a, b + 1)
    }
    listed = {(p, n) for p, held in ranges.items() for n in held}
    text = "\n".join(f"- {f.path}: {f.why}\n" + "\n".join(f.outline[:12]) for f in spec.files[:10])
    read = "\n".join(
        "\n".join(line for n, line in enumerate(texts[p].splitlines(), 1) if n in held)
        for p, held in ranges.items()
        if p in texts
    )
    lines = {(p, n) for p, held in gold.items() for n in held}
    return {
        "id": task["id"],
        "files": share(len(gold.keys() & shown.keys()), len(gold)),
        "symbols": share(len(hit), len(names)),
        "complete": float(hit == names) if names else None,
        "lines": share(len(lines & listed), len(lines)),
        "needs": share(sum(a in ranges.get(p, set()) for p, a, _ in needed), len(needed)),
        "excess": share(len(listed - useful), len(listed)),
        "ranges": estimate_tokens(read),
        "whole": sum(estimate_tokens(texts[p]) for p in shown if p in texts),
        "list": estimate_tokens(text),
        "ms": took * 1000,
        "missed": sorted(f"{p}:{n}" for p, n in names - hit),
    }


def development() -> list[dict[str, Any]]:
    """Pull requests of the same projects outside the measured tasks, maintenance aside."""
    measured = {t["fix"] for t in harness.load()}
    rows = json.loads((harness.HERE / "candidates.json").read_text())
    return [
        row | {"id": row["fix"][:8], "request": re.sub(r"\s*\(#\d+\)$", "", row["subject"])}
        for row in rows
        if row["fix"] not in measured and "maintenance" not in row["verdict"]
    ]


def main(verbose: bool = False, dev: bool = False) -> None:
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for task in development() if dev else harness.load():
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
    summary: dict[str, float] = {"tasks": len(rows)}
    for key in ("files", "symbols", "complete", "lines", "needs", "excess"):
        summary[key] = round(mean(r[key] for r in rows if r[key] is not None), 3)
    for key in ("ranges", "whole", "list", "ms"):
        summary[key] = round(median(r[key] for r in rows))
    typer.echo(json.dumps(summary))


if __name__ == "__main__":
    typer.run(main)
