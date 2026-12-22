"""Project rules: what a repository declares in `jamnik.toml` and JAMNIK enforces on every
change an agent makes, whatever the agent or model.

    [rules]
    protected = ["db/migrations", "src/billing/*"]   # agents may not change these
    approve = ["infra"]                               # a change here waits for you
    gates = ["test", "lint", "typecheck"]             # checks the repository must define
    max_files = 10                                    # change size limits
    max_lines = 400
    tests_intact = true                               # no removed or newly skipped tests

    [[rules.boundaries]]
    source = "src/shop/domain"                        # files these rules apply to
    forbid = ["shop.web", "requests", "src/ui"]       # Python modules, JS packages or paths

Rules are read from the repository the user trusted, never from an agent's worktree, and the
file is part of what workspace trust covers: editing it needs trust again, and an agent that
writes it stops its run. A pattern without `*` matches the path and everything below it;
`*` matches any characters, `/` included.

Every check is deterministic: a model never decides whether a rule holds. Only new violations
count; an import that was already there before the change is not the agent's doing.
"""

from __future__ import annotations

import ast
import fnmatch
import os
import re
import tomllib
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from jamnik.ir import Model
from jamnik.repo import Repo, is_test, py_imports
from jamnik.runners import Outcome

FILE = "jamnik.toml"


class Boundary(Model):
    source: str
    forbid: tuple[str, ...]


class Rules(Model):
    protected: tuple[str, ...] = ()
    approve: tuple[str, ...] = ()
    boundaries: tuple[Boundary, ...] = ()
    gates: tuple[str, ...] = ()
    max_files: int | None = None
    max_lines: int | None = None
    tests_intact: bool = True


class RulesError(ValueError):
    """`jamnik.toml` exists but cannot be read as rules."""


class Violation(Model):
    # Rules-protected, Rules-approve, Rules-boundary, Rules-size, Rules-gates, Tests-intact,
    # Tests-edited
    rule: str
    statement: str
    problems: tuple[str, ...]
    blocking: bool  # refutes the change; otherwise it waits for the user
    decision: bool = False  # waits for the user's decision, not for evidence


def load(root: Path) -> Rules:
    path = root / FILE
    if not path.is_file():
        return Rules()
    try:
        data = tomllib.loads(path.read_text())
        return Rules.model_validate(data.get("rules", {}))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, ValidationError) as e:
        raise RulesError(f"{FILE} is not valid: {str(e).splitlines()[0]}") from e


def matches(path: str, pattern: str) -> bool:
    pattern = pattern.strip("/")
    if "*" in pattern:
        return fnmatch.fnmatchcase(path, pattern)
    return path == pattern or path.startswith(pattern + "/")


# Test definitions and the markers that switch a test off, per language family.
_PY_TEST = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)", re.MULTILINE)
_JS_TEST = re.compile(r"""\b(?:it|test)\s*\(\s*(["'`])(.+?)\1""")
_SKIP = re.compile(
    r"@pytest\.mark\.(?:skip|xfail)\b|\bpytest\.(?:skip|xfail)\(|@unittest\.skip"
    r"|\b(?:it|test|describe)\.(?:skip|todo)\s*\(|\bx(?:it|describe|test)\s*\("
)
# A request that asks for test removal is the user's decision, not tampering.
_REMOVE_TESTS = re.compile(
    r"\b(?:usu[nń]\w*|skasuj\w*|wy[lł][aą]cz\w*|pomi[nń]\w*|remove|delete|drop|skip|disable)\b"
    r".{0,40}\btest",
    re.IGNORECASE,
)


def test_names(path: str, text: str) -> set[str]:
    if path.endswith(".py"):
        return set(_PY_TEST.findall(text))
    return {name for _, name in _JS_TEST.findall(text)}


# What the HEAD version of a test file does on the changed code, or None when it cannot be run on
# its own. `verify` provides it; without it the check stays by name.
OldTests = Callable[[str, str], Outcome | None]


def _edited(path: str, before: str, after: str) -> set[str]:
    """Python tests present in both versions whose code differs, formatting aside."""
    if not path.endswith(".py"):
        return set()

    def bodies(text: str) -> dict[str, str]:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return {}
        return {
            n.name: ast.dump(n)
            for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name.startswith("test")
        }

    old, new = bodies(before), bodies(after)
    return {name for name in old.keys() & new.keys() if old[name] != new[name]}


def _tests_intact(
    repo: Repo, changed: tuple[str, ...], old_tests: OldTests | None
) -> list[Violation]:
    """A change that removes, switches off, or edits existing tests is judged by what the old
    tests say about the new code. If the HEAD version of the file still passes, the change hid
    nothing: a test was replaced by a stronger one, or renamed. If it fails, a removed or
    disabled test refutes the change, and an edited one waits for the user, because the change
    alters behavior a test pinned. When the old version cannot run alone, a removed or disabled
    test refutes the change by name."""
    refuted: list[str] = []
    pinned: list[str] = []
    for path in changed:
        if not is_test(path):
            continue
        before = repo.git("show", f"HEAD:{path}")
        if not before:
            continue  # a new test file
        after = repo.text(path) or ""
        removed = sorted(test_names(path, before) - test_names(path, after))
        skipped = len(_SKIP.findall(after)) - len(_SKIP.findall(before))
        edited = sorted(_edited(path, before, after))
        if not (removed or skipped > 0 or edited):
            continue
        old = old_tests(path, before) if old_tests else None
        if old is not None and not (old.failed or old.unloadable):
            continue
        failing = "; its old version fails on the new code" if old is not None else ""
        if removed:
            refuted.append(f"{path}: removed {', '.join(removed[:5])}{failing}")
        if skipped > 0:
            refuted.append(f"{path}: {skipped} more skipped or disabled test(s){failing}")
        if edited and old is not None and not (removed or skipped > 0):
            pinned.append(f"{path}: edited {', '.join(edited[:5])}; the old version fails")
    found: list[Violation] = []
    if refuted:
        found.append(
            Violation(
                rule="Tests-intact",
                statement="Existing tests are neither removed nor switched off.",
                problems=tuple(refuted),
                blocking=True,
            )
        )
    if pinned:
        found.append(
            Violation(
                rule="Tests-edited",
                statement="Edited tests still pass in their old form, or you confirm the change.",
                problems=tuple(pinned),
                blocking=False,
                decision=True,
            )
        )
    return found


def _imported(path: str, text: str) -> set[str]:
    """What a file imports: dotted modules for Python; for JS and TS, package names and
    relative imports as repository paths."""
    if path.endswith(".py"):
        return py_imports(path, text)
    found: set[str] = set()
    for spec in _ANY_JS_IMPORT.findall(text):
        found.add(
            os.path.normpath(os.path.join(os.path.dirname(path), spec))
            if spec.startswith(".")
            else spec
        )
    return found


_ANY_JS_IMPORT = re.compile(r"""(?:\bfrom\s+|\bimport\s*\(?\s*|\brequire\(\s*)["']([^"']+)["']""")


def _forbidden(name: str, forbid: str) -> bool:
    """A path pattern (with `/`) matches repository paths; anything else is a module or package
    and matches itself and its submodules: `shop.web.views`, `lodash/fp`."""
    if "/" in forbid:
        return matches(name, forbid)
    return name == forbid or name.startswith((forbid + ".", forbid + "/"))


def _boundaries(rules: Rules, repo: Repo, changed: tuple[str, ...]) -> Violation | None:
    problems: list[str] = []
    for path in changed:
        for b in rules.boundaries:
            if not matches(path, b.source):
                continue
            text = repo.text(path)
            if text is None:
                continue
            new = _imported(path, text) - _imported(path, repo.git("show", f"HEAD:{path}"))
            problems += [
                f"{path} now imports {name} (forbidden in {b.source})"
                for name in sorted(new)
                if any(_forbidden(name, f) for f in b.forbid)
            ]
    if not problems:
        return None
    return Violation(
        rule="Rules-boundary",
        statement="No new import crosses a boundary in jamnik.toml.",
        problems=tuple(problems),
        blocking=True,
    )


def _size(repo: Repo, changed: tuple[str, ...]) -> tuple[int, int]:
    lines = 0
    for row in repo.git("diff", "--numstat", "HEAD", "--", *changed).splitlines():
        added, removed, _ = row.split("\t", 2)
        lines += int(added) + int(removed) if added.isdigit() and removed.isdigit() else 0
    tracked = set(repo.git("ls-files", "--", *changed).splitlines())
    for path in changed:
        if path not in tracked and (text := repo.text(path)) is not None:
            lines += len(text.splitlines())
    return len(changed), lines


def check(
    rules: Rules,
    repo: Repo,
    changed: tuple[str, ...],
    raw: str,
    old_tests: OldTests | None = None,
) -> list[Violation]:
    """Every rule a change against HEAD breaks. Empty when the change keeps them all."""
    found: list[Violation] = []
    if hit := [p for p in changed if any(matches(p, g) for g in rules.protected)]:
        found.append(
            Violation(
                rule="Rules-protected",
                statement="No protected path in jamnik.toml changed.",
                problems=tuple(f"protected: {p}" for p in hit),
                blocking=True,
            )
        )
    if v := _boundaries(rules, repo, changed):
        found.append(v)
    if rules.max_files is not None or rules.max_lines is not None:
        files, lines = _size(repo, changed)
        over = [
            *(
                [f"{files} files changed (limit {rules.max_files})"]
                if rules.max_files is not None and files > rules.max_files
                else []
            ),
            *(
                [f"{lines} lines changed (limit {rules.max_lines})"]
                if rules.max_lines is not None and lines > rules.max_lines
                else []
            ),
        ]
        if over:
            found.append(
                Violation(
                    rule="Rules-size",
                    statement="The change stays within the size limits in jamnik.toml.",
                    problems=tuple(over),
                    blocking=True,
                )
            )
    if rules.tests_intact and not _REMOVE_TESTS.search(raw):
        found += _tests_intact(repo, changed, old_tests)
    if missing := [g for g in rules.gates if repo.command(g) is None]:
        found.append(
            Violation(
                rule="Rules-gates",
                statement="Every quality gate jamnik.toml requires has a command.",
                problems=tuple(f"no {g} command in the repository" for g in missing),
                blocking=False,
            )
        )
    if hit := [p for p in changed if any(matches(p, g) for g in rules.approve)]:
        found.append(
            Violation(
                rule="Rules-approve",
                statement="Changes to these paths wait for your approval.",
                problems=tuple(f"needs approval: {p}" for p in hit),
                blocking=False,
                decision=True,
            )
        )
    return found
