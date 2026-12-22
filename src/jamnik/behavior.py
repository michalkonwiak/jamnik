"""What a change did to the software's behavior, as tests show it (ADR 0022, ADR 0023).

Tests are read as statements about behavior, not as proof the change is right. The agent's own
tests say what it meant to add; the repository's existing tests say what was true before. Each
side is run against the other side's code:

- the change's tests on the code before it: a failure names behavior the change added;
- the old version of a test the change edited or removed, on the changed code: a failure names
  earlier behavior the change altered or dropped.

Nothing here decides whether a behavior was wanted; the request decides that, and the person
reads it. Absence of a finding is not absence of change: what no test exercises is listed as
untested, and every answer that could not be determined says why.
"""

from __future__ import annotations

from pathlib import Path

from jamnik.ir import Model
from jamnik.runners import Outcome

TWIN = "__jamnik_before"


class Behavior(Model):
    """The behavior delta of a change, with what could not be determined."""

    # Tests of the change that fail on the code before it (parameters dropped). None when not
    # determined; `notes` says why.
    added: tuple[str, ...] | None
    # Test files of the change that do not load on the code before it: all of it is new.
    added_files: tuple[str, ...] = ()
    # Existing tests the change edited whose old version fails on the changed code.
    changed: tuple[str, ...] = ()
    # Existing tests the change removed or switched off whose old version fails on it.
    removed: tuple[str, ...] = ()
    # Changed source files that no test depends on: their behavior is not exercised at all.
    untested: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def twin_of(path: str) -> str:
    """Where the HEAD version of a test file runs next to the original."""
    head, dot, rest = Path(path).name.partition(".")
    return str(Path(path).with_name(f"{head}{TWIN}{dot}{rest}"))


def earlier(
    path: str, outcome: Outcome, names_after: set[str]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(changed, removed): the old tests of `path` that fail on the changed code, split by
    whether the change kept a test of that name. Ids are given under the original path."""
    twin = twin_of(path)
    changed: list[str] = []
    removed: list[str] = []
    for test in outcome.failed:
        file, _, name = test.partition("::")
        if file != twin:
            continue
        test_id = f"{path}::{name}"
        (changed if name.split("::")[-1] in names_after else removed).append(test_id)
    if twin in outcome.unloadable:
        removed.append(f"{path} (its old version fails as a whole on the changed code)")
    return tuple(changed), tuple(removed)
