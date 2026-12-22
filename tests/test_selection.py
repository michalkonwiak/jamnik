"""Test selection: which tests depend on a change, when the answer must be "all", and how
`verify` uses a selection to fail fast without ever passing early."""

import subprocess
import sys
from pathlib import Path

import pytest

from jamnik import store, trust, verify
from jamnik.compiler import compile_task
from jamnik.repo import scan
from jamnik.runners import narrow
from jamnik.selection import select

PYTHON = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable

FILES = {
    "pyproject.toml": '[project]\nname = "pkg"\n\n[tool.pytest.ini_options]\n',
    "src/pkg/__init__.py": "",
    "src/pkg/a.py": "def a():\n    return 1\n",
    "src/pkg/b.py": "from pkg.a import a\n\ndef b():\n    return a() + 1\n",
    "src/pkg/c.py": "def c():\n    return 3\n",
    "tests/conftest.py": "",
    "tests/helpers.py": "from pkg.c import c\n",
    "tests/test_b.py": "from pkg.b import b\n\ndef test_b():\n    assert b() == 2\n",
    "tests/test_c.py": "from pkg.c import c\n\ndef test_c():\n    assert c() == 3\n",
    "tests/test_uses_helper.py": "from tests.helpers import c\n",
    "tests/test_patches.py": 'def test_p(monkeypatch):\n    monkeypatch.setattr("pkg.a.a", lambda: 0)\n',
}


def make_repo(root: Path, files: dict[str, str] = FILES) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    env = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", *env, "commit", "-qm", "init"], cwd=root, check=True)
    return root


def test_a_change_selects_the_tests_that_depend_on_it_transitively(tmp_path: Path) -> None:
    repo = scan(make_repo(tmp_path))
    chosen = select(repo, ["src/pkg/a.py"])
    # test_b imports b, which imports a; test_patches names pkg.a in a string.
    assert chosen.tests == ("tests/test_b.py", "tests/test_patches.py")


def test_a_helper_next_to_tests_is_followed_to_the_tests_that_use_it(tmp_path: Path) -> None:
    repo = scan(make_repo(tmp_path))
    assert select(repo, ["src/pkg/c.py"]).tests == (
        "tests/test_c.py",
        "tests/test_uses_helper.py",
    )
    assert select(repo, ["tests/helpers.py"]).tests == ("tests/test_uses_helper.py",)


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        (["tests/conftest.py"], "shared setup"),
        (["src/pkg/__init__.py"], "shared setup"),
        (["pyproject.toml"], "not source code"),
        (["src/pkg/gone.py"], "deleted or renamed"),
        ([], "nothing changed"),
    ],
)
def test_an_unbounded_change_runs_the_full_suite(
    tmp_path: Path, changed: list[str], reason: str
) -> None:
    chosen = select(scan(make_repo(tmp_path)), changed)
    assert chosen.tests == ()
    assert reason in chosen.reason


def test_code_no_test_imports_runs_the_full_suite(tmp_path: Path) -> None:
    files = {**FILES, "src/pkg/lonely.py": "X = 1\n"}
    chosen = select(scan(make_repo(tmp_path, files)), ["src/pkg/lonely.py"])
    assert chosen.tests == ()
    assert "no test imports" in chosen.reason


def test_an_ambiguous_module_name_keeps_every_candidate(tmp_path: Path) -> None:
    files = {
        **FILES,
        "x/util.py": "U = 1\n",
        "y/util.py": "U = 2\n",
        "tests/test_util.py": "import util\n",
    }
    assert "tests/test_util.py" in select(scan(make_repo(tmp_path, files)), ["y/util.py"]).tests


def test_a_test_with_dynamic_imports_is_always_selected(tmp_path: Path) -> None:
    files = {**FILES, "tests/test_dyn.py": "import importlib\nimportlib.import_module(NAME)\n"}
    assert "tests/test_dyn.py" in select(scan(make_repo(tmp_path, files)), ["src/pkg/c.py"]).tests


def test_a_repository_larger_than_the_scan_runs_the_full_suite(tmp_path: Path) -> None:
    repo = scan(make_repo(tmp_path))
    repo.complete = False
    assert select(repo, ["src/pkg/a.py"]).tests == ()


def test_typescript_relative_imports_are_followed_but_path_aliases_stop_selection(
    tmp_path: Path,
) -> None:
    files = {
        "package.json": '{"scripts": {"test": "vitest run"}}',
        "src/money.ts": "export const m = 1;\n",
        "src/cart.ts": "import { m } from './money';\nexport const c = m;\n",
        "src/cart.test.ts": "import { c } from './cart';\n",
        "src/other.test.ts": "export {};\n",
    }
    repo = scan(make_repo(tmp_path, files))
    assert select(repo, ["src/money.ts"]).tests == ("src/cart.test.ts",)

    (tmp_path / "tsconfig.json").write_text('{"compilerOptions": {"paths": {"@/*": ["src/*"]}}}')
    chosen = select(scan(tmp_path), ["src/money.ts"])
    assert chosen.tests == ()
    assert "path aliases" in chosen.reason


@pytest.mark.parametrize(
    ("command", "script", "expected"),
    [
        ("uv run pytest", None, ["uv", "run", "pytest", "tests/test_b.py"]),
        ("make test", None, None),
        ("npm test", "vitest run", ["npm", "test", "--", "src/a.test.ts"]),
        ("pnpm test", "vitest run", ["pnpm", "test", "src/a.test.ts"]),
        ("npm test", "vitest run && eslint .", None),
        ("npm test", "node scripts/test.js", None),
    ],
)
def test_only_commands_that_take_test_files_are_narrowed(
    tmp_path: Path, command: str, script: str | None, expected: list[str] | None
) -> None:
    files = {"package.json": f'{{"scripts": {{"test": "{script}"}}}}'} if script else {}
    repo = scan(make_repo(tmp_path, {**files, "README.md": "x\n"}))
    tests = ("tests/test_b.py",) if "pytest" in command or command == "make test" else ()
    tests = tests or ("src/a.test.ts",)
    assert narrow(command, tests, repo) == expected


# A stand-in for pytest: logs its arguments, fails when a given test file says FAIL; with no
# arguments it checks every test file, as the full suite would.
FAKE_PYTEST = f"""#!{PYTHON}
import sys, pathlib
pathlib.Path("calls.log").open("a").write(" ".join(sys.argv[1:]) + "\\n")
files = sys.argv[1:] or [str(p) for p in pathlib.Path("tests").glob("test_*.py")]
sys.exit(1 if any("FAIL" in pathlib.Path(f).read_text() for f in files) else 0)
"""


@pytest.fixture
def slow_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = make_repo(tmp_path / "repo")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "pytest").write_text(FAKE_PYTEST)
    (bin_dir / "pytest").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{Path('/usr/bin')}:{Path('/bin')}")
    trust.grant(scan(root))
    store.record_check_time(root, "pytest", 120.0)  # the suite is known to be slow
    return root


def calls(root: Path) -> list[str]:
    return (root / "calls.log").read_text().splitlines()


def run_verify(root: Path) -> verify.Bundle:
    repo = scan(root)
    return verify.verify(compile_task("popraw a", repo, None).spec, 1, repo)


def test_a_failing_selection_refutes_without_the_full_suite(slow_repo: Path) -> None:
    (slow_repo / "src/pkg/b.py").write_text("from pkg.a import a\n\ndef b():\n    return 0\n")
    (slow_repo / "tests/test_b.py").write_text("# FAIL\n")

    bundle = run_verify(slow_repo)

    test = next(f for f in bundle.checks if f.id == "DoD-test")
    assert test.verdict is verify.Verdict.REFUTED
    assert "full suite was not run" in test.reason
    assert calls(slow_repo) == ["tests/test_b.py"]


def test_a_passing_selection_still_needs_the_full_suite(slow_repo: Path) -> None:
    (slow_repo / "tests/test_c.py").write_text("# FAIL: broken before, outside the selection\n")
    env = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", *env, "commit", "-qam", "break c"], cwd=slow_repo, check=True)
    trust.grant(scan(slow_repo))
    (slow_repo / "src/pkg/b.py").write_text("from pkg.a import a\n\ndef b():\n    return 2\n")

    bundle = run_verify(slow_repo)

    test = next(f for f in bundle.checks if f.id == "DoD-test")
    assert test.verdict is verify.Verdict.REFUTED, "the full suite decides, not the selection"
    assert calls(slow_repo) == ["tests/test_b.py", ""]


def test_a_fast_suite_is_never_narrowed(slow_repo: Path) -> None:
    store.record_check_time(slow_repo, "pytest", 2.0)
    (slow_repo / "src/pkg/b.py").write_text("from pkg.a import a\n\ndef b():\n    return 2\n")
    run_verify(slow_repo)
    assert calls(slow_repo) == [""]


def test_a_narrowed_run_accepts_only_test_files_of_the_repository(slow_repo: Path) -> None:
    repo = scan(slow_repo)
    with pytest.raises(ValueError, match="not test files"):
        verify.run_command("pytest", repo, tests=("--collect-only",))
    with pytest.raises(ValueError, match="not test files"):
        verify.run_command("pytest", repo, tests=("src/pkg/a.py",))
