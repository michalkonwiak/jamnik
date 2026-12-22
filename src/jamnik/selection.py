"""Which tests to run first for a change, and when the only honest answer is all of them.

`verify` uses a selection to fail fast, never to pass early: when the selected tests fail, the
test check is refuted at once; when they pass, the full suite still runs and decides. So a
selection can save time on a failing round and can never turn a failure into a pass.

The dependency graph errs towards selecting more. It follows imports transitively, keeps every
candidate when a module name is ambiguous, treats a file with dynamic imports as depending on
everything, and selects a test that names a module in a string (`mock.patch("shop.cart.x")`).
Whenever the scope cannot be bounded (a changed file that is not source code, shared test
setup, a deleted file, path aliases, a repository larger than the scan) there is no selection.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from jamnik.repo import Repo, is_test, py_imports

PY = ".py"
JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
SOURCE = (PY, *JS)
# Files that set up many tests at once: a change to one can affect any test.
SHARED_SETUP = re.compile(
    r"(?:^|/)(?:conftest\.py|__init__\.py|setup\.py|index\.[cm]?[jt]sx?"
    r"|[^/]*(?:setup|config|fixture)[^/]*\.[cm]?[jt]sx?|[^/]*config[^/]*\.py)$",
    re.IGNORECASE,
)
DYNAMIC = re.compile(
    r"importlib\.import_module\(|__import__\(|\bimport\(\s*[^\s'\"`)]|require\(\s*[^\s'\"`)]"
)
TEST_MODULE = re.compile(r"(?:^|/)test_[^/]*\.py$|_test\.py$|\.(?:test|spec)\.[cm]?[jt]sx?$")


@dataclass(frozen=True)
class Selection:
    """Test files to run first, or none with the reason the full suite is needed."""

    tests: tuple[str, ...]
    reason: str


def full(reason: str) -> Selection:
    return Selection((), reason)


def is_test_module(path: str) -> bool:
    """A file a test runner collects, as opposed to a helper that lives next to tests."""
    return is_test(path) and bool(TEST_MODULE.search(path))


def _aliases(repo: Repo) -> str | None:
    """Why relative-import resolution would miss JS/TS edges here, if it would."""
    for name in repo.files:
        config = Path(name).name.startswith(("tsconfig", "jsconfig")) and name.endswith(".json")
        if config and '"paths"' in (repo.text(name) or ""):
            return f"{name} defines path aliases"
        if Path(name).name == "pnpm-workspace.yaml":
            return "the repository is a pnpm workspace"
        if Path(name).name == "package.json":
            text = repo.text(name) or ""
            if '"workspaces"' in text or '"imports"' in text:
                return f"{name} defines workspaces or import maps"
    return None


def _dotted(path: str) -> list[str]:
    """Module names a Python file can be imported as, longest first, at least two parts."""
    parts = path.removesuffix(PY).split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


class Graph:
    """Reverse imports over every source file the scan found."""

    def __init__(self, repo: Repo) -> None:
        self.repo = repo
        self.sources = [f for f in repo.files if f.endswith(SOURCE)]
        modules: dict[str, list[str]] = {}
        for f in self.sources:
            if f.endswith(PY):
                parts = f.removesuffix(PY).split("/")
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                for i in range(len(parts)):
                    modules.setdefault(".".join(parts[i:]), []).append(f)
        self.importers: dict[str, set[str]] = {}
        self.dynamic: set[str] = set()
        for f in self.sources:
            text = repo.text(f) or ""
            if DYNAMIC.search(text):
                self.dynamic.add(f)
            for target in self._imports(f, text, modules):
                self.importers.setdefault(target, set()).add(f)

    def _imports(self, path: str, text: str, modules: dict[str, list[str]]) -> set[str]:
        if path.endswith(PY):
            # Unlike `Repo.imports`, an ambiguous name keeps every candidate.
            return {f for name in py_imports(path, text) for f in modules.get(name, [])} - {path}
        return set(self.repo.imports(path))

    def affected(self, changed: list[str]) -> set[str]:
        """Every source file that imports a changed file, directly or not, plus the changed
        files and every file with dynamic imports (it may import anything)."""
        seen = set(changed) | self.dynamic
        queue = deque(seen)
        while queue:
            for importer in self.importers.get(queue.popleft(), ()):
                if importer not in seen:
                    seen.add(importer)
                    queue.append(importer)
        return seen


def _path_reason(repo: Repo, path: str) -> str | None:
    """Why a change to `path` alone makes the scope unknowable, if it does."""
    reasons = (
        (not repo.exists(path), f"{path} was deleted or renamed"),
        (not path.endswith(SOURCE), f"{path} is not source code"),
        (bool(SHARED_SETUP.search(path)) and not is_test_module(path), f"{path} is shared setup"),
    )
    if found := next((why for hit, why in reasons if hit), None):
        return found
    return _aliases(repo) if path.endswith(JS) else None


def _unbounded(repo: Repo, changed: list[str]) -> str | None:
    """Why no set of tests can be trusted to cover this change, if none can."""
    if not repo.complete:
        return "the repository has more files than JAMNIK scans"
    if not changed:
        return "nothing changed"
    return next((why for p in changed if (why := _path_reason(repo, p))), None)


def select(repo: Repo, changed: list[str]) -> Selection:
    """The test modules that can observe a change to `changed`, or why that is unknowable."""
    if why := _unbounded(repo, changed):
        return full(why)
    graph = Graph(repo)
    affected = graph.affected(changed)
    names = {n for p in changed if p.endswith(PY) for n in _dotted(p)}
    tests = {t for t in affected if is_test_module(t)}
    tests |= {
        t
        for t in graph.sources
        if is_test_module(t) and names and any(n in (repo.text(t) or "") for n in names)
    }
    if not tests:
        return full("no test imports the changed files")
    return Selection(tuple(sorted(tests)), f"{len(tests)} test files depend on the change")


def untested(repo: Repo, changed: list[str]) -> tuple[str, ...]:
    """Changed source files that no test can observe: no test module imports them, directly or
    not, or names their module. Errs towards calling a file tested, like `select`: a file with
    dynamic imports counts as depending on everything."""
    sources = [p for p in changed if p.endswith(SOURCE) and not is_test(p) and repo.exists(p)]
    if (
        not sources
        or not repo.complete
        or (any(p.endswith(JS) for p in sources) and _aliases(repo))
    ):
        return ()
    graph = Graph(repo)
    test_texts = [repo.text(t) or "" for t in graph.sources if is_test_module(t)]
    found: list[str] = []
    for path in sources:
        if SHARED_SETUP.search(path):
            continue
        if any(is_test_module(t) for t in graph.affected([path])):
            continue
        names = _dotted(path) if path.endswith(PY) else []
        if any(n in text for n in names for text in test_texts):
            continue
        found.append(path)
    return tuple(found)
