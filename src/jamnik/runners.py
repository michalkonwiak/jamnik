"""Test runners JAMNIK can drive beyond "run the command": run single test files, and read which
tests failed. Everything language-specific about test output lives here (ADR 0023).

A runner is one table entry, not a plugin. A repository's test command keeps working without
one; JAMNIK then runs the whole command and reads only its exit code, and every answer that
needs single files or failing test names says it was not determined.
"""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from jamnik.repo import Repo

PY = (".py",)
JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")


@dataclass(frozen=True)
class Outcome:
    """Which tests a run reports as failed. Test ids drop parameters, so a parametrized test
    counts once."""

    failed: tuple[str, ...]
    # Test files that did not load at all (an import of something that does not exist).
    unloadable: tuple[str, ...]
    # False when the output was cut short or names fewer failures than its summary counts.
    complete: bool


@dataclass(frozen=True)
class Runner:
    name: str
    suffixes: tuple[str, ...]
    # Flags that change only what the runner prints, added to narrowed runs whose output is read.
    report_args: tuple[str, ...]
    # Reads failed tests from the output of a run that exited non-zero; None while the runner's
    # output is not read yet. Returns None when the output names no failure it can read.
    parse: Callable[[str], Outcome | None] | None


_PYTEST_LINE = re.compile(r"^(FAILED|ERROR) (\S+?)(?:\[[^\]\n]*\])?(?: - .*)?$", re.MULTILINE)
_PYTEST_COUNT = re.compile(r"^=+ .*?\b(\d+) failed", re.MULTILINE)


def _parse_pytest(output: str) -> Outcome | None:
    failed: list[str] = []
    unloadable: list[str] = []
    for kind, name in _PYTEST_LINE.findall(output):
        if "::" in name:
            failed.append(name)
        elif kind == "ERROR":
            unloadable.append(name)
    if not failed and not unloadable:
        return None
    counted = _PYTEST_COUNT.search(output)
    complete = "short test summary info" in output and (
        counted is None or len(_PYTEST_LINE.findall(output)) >= int(counted.group(1))
    )
    return Outcome(
        failed=tuple(dict.fromkeys(failed)),
        unloadable=tuple(dict.fromkeys(unloadable)),
        complete=complete,
    )


PYTEST = Runner("pytest", PY, ("-q", "--tb=no", "-rfE"), _parse_pytest)
VITEST = Runner("vitest", JS, (), None)
JEST = Runner("jest", JS, (), None)
RUNNERS = (PYTEST, VITEST, JEST)


@dataclass(frozen=True)
class Command:
    """A test command a runner understands, and where test files go in its argv."""

    runner: Runner
    argv: tuple[str, ...]
    # Put before the files (npm passes what follows `--` to the script).
    separator: tuple[str, ...] = ()

    def narrow(self, tests: tuple[str, ...], report: bool = False) -> list[str] | None:
        """The argv that runs only `tests`, or None when none of them is this runner's."""
        picked = [t for t in tests if t.endswith(self.runner.suffixes)]
        if not picked:
            return None
        extra = self.runner.report_args if report else ()
        return [*self.argv, *self.separator, *extra, *picked]


def detect(command: str, repo: Repo) -> Command | None:
    """The runner behind a repository's test command, or None when the command cannot take test
    files (a Makefile target, a script with several steps)."""
    try:
        argv = tuple(shlex.split(command))
    except ValueError:
        return None
    if not argv:
        return None
    names = [Path(a).name for a in argv]
    if "pytest" in argv or names[0] in ("pytest", "py.test"):
        return Command(PYTEST, argv)
    for runner in (VITEST, JEST):
        if runner.name in names:
            return Command(runner, argv)
    if script := _package_test_script(argv, repo):
        runner = VITEST if script == VITEST.name else JEST
        return Command(runner, argv, ("--",) if argv[0] == "npm" else ())
    return None


def _package_test_script(argv: tuple[str, ...], repo: Repo) -> str | None:
    """For `npm test` and the like: the runner, when the `test` script is one vitest or jest
    command with no shell syntax."""
    if Path(argv[0]).name not in ("npm", "pnpm", "yarn") or list(argv[1:]) not in (
        ["test"],
        ["run", "test"],
    ):
        return None
    try:
        scripts = json.loads(repo.text("package.json") or "{}").get("scripts", {})
    except json.JSONDecodeError:
        return None
    script = str(scripts.get("test", ""))
    words = script.split()
    if words and words[0] in (VITEST.name, JEST.name) and not re.search(r"[;&|<>`$]", script):
        return words[0]
    return None


def narrow(
    command: str, tests: tuple[str, ...], repo: Repo, report: bool = False
) -> list[str] | None:
    found = detect(command, repo)
    return found.narrow(tests, report) if found else None
