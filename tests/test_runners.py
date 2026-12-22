"""Test runner adapters: which commands take single files, and reading failed tests."""

from pathlib import Path

import pytest

from jamnik.repo import scan
from jamnik.runners import PYTEST, Outcome, detect
from tests.test_selection import make_repo

PYTEST_OUTPUT = """\
tests/test_a.py ..F.F                                                    [100%]
=========================== short test summary info ============================
FAILED tests/test_a.py::test_one[10-522] - assert 495 == 522
FAILED tests/test_a.py::test_one[11-575] - assert 540 == 575
FAILED tests/test_a.py::TestCart::test_total
ERROR tests/test_b.py - ImportError: cannot import name 'vat'
==================== 3 failed, 2 passed, 1 error in 0.12s =====================
"""


def test_pytest_failures_are_read_per_test_with_parameters_dropped() -> None:
    assert PYTEST.parse is not None
    assert PYTEST.parse(PYTEST_OUTPUT) == Outcome(
        failed=("tests/test_a.py::test_one", "tests/test_a.py::TestCart::test_total"),
        unloadable=("tests/test_b.py",),
        complete=True,
    )


def test_pytest_output_cut_before_its_summary_is_marked_incomplete() -> None:
    assert PYTEST.parse is not None
    cut = PYTEST_OUTPUT.split("short test summary info")[1]

    outcome = PYTEST.parse(cut)

    assert outcome is not None
    assert not outcome.complete


def test_pytest_output_that_names_no_failure_reads_as_unknown() -> None:
    assert PYTEST.parse is not None
    assert PYTEST.parse("INTERNALERROR> something broke\n") is None


@pytest.mark.parametrize(
    ("command", "runner", "narrowed"),
    [
        ("uv run pytest", "pytest", ["uv", "run", "pytest", "-q", "--tb=no", "-rfE", "t.py"]),
        ("npx vitest run", "vitest", ["npx", "vitest", "run", "t.test.ts"]),
    ],
)
def test_report_flags_only_change_what_a_runner_prints(
    tmp_path: Path, command: str, runner: str, narrowed: list[str]
) -> None:
    repo = scan(make_repo(tmp_path, {"README.md": "x\n"}))
    found = detect(command, repo)

    assert found is not None
    assert found.runner.name == runner
    assert found.narrow(("t.py", "t.test.ts"), report=True) == narrowed
