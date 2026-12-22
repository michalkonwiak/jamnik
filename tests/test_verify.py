import json
from pathlib import Path

from typer.testing import CliRunner

from jamnik import store, trust
from jamnik.cli import app
from jamnik.compiler import compile_task
from jamnik.repo import scan
from tests.test_compiler import FakeBackend, draft

FIXTURE = Path(__file__).parent / "fixtures" / "shop"
MAKEFILE = "test:\n\ttrue\nlint:\n\tfalse\ntypecheck:\n\ttrue\n"


def compiled(repo_root: Path, kind: str = "bugfix") -> int:
    """Record a compile whose criteria cover each kind of check."""
    criteria = [
        {
            "statement": "Suite passes",
            "covers": [0],
            "check": {"kind": "command", "detail": "make test"},
        },
        {
            "statement": "Smoke run",
            "covers": [],
            "check": {"kind": "command", "detail": "python -m shop.smoke"},
        },
        {
            "statement": "Rounding is covered",
            "covers": [0],
            "check": {"kind": "test", "detail": "test apply_discount(999, 33)"},
        },
    ]
    repo = scan(repo_root)
    spec = compile_task("napraw rabat", repo, FakeBackend(draft(kind=kind, criteria=criteria))).spec
    return store.record(repo.root, "fake", None, spec, None)


def run(repo_root: Path, *args: str):
    return CliRunner().invoke(app, ["verify", "-C", str(repo_root), *args])


def test_verdicts_come_from_exit_codes_and_judgment_stays_inconclusive(shop_git: Path) -> None:
    (shop_git / "Makefile").write_text(MAKEFILE)
    trust.grant(scan(shop_git))  # new check commands need trust
    compile_id = compiled(shop_git)

    result = run(shop_git, "--json")

    assert result.exit_code == 1
    bundle = json.loads(result.stdout)
    assert bundle["compile_id"] == compile_id
    checks = {f["id"]: f["verdict"] for f in bundle["checks"]}
    assert checks == {"DoD-test": "confirmed", "DoD-lint": "refuted", "DoD-typecheck": "confirmed"}
    criteria = {f["statement"]: (f["verdict"], f["reason"]) for f in bundle["criteria"]}
    assert criteria["Suite passes"] == ("confirmed", "exit 0")
    assert criteria["Smoke run"][0] == "inconclusive"
    assert "did not run" in criteria["Smoke run"][1]
    assert criteria["Rounding is covered"] == ("refuted", "no test file was added or changed")
    assert sorted(r["command"] for r in bundle["runs"]) == [
        "make lint",
        "make test",
        "make typecheck",
    ]
    assert bundle["changed_files"] == ["Makefile"]


def test_a_test_criterion_is_met_by_a_changed_test_file_and_a_passing_suite(
    shop_git: Path,
) -> None:
    (shop_git / "Makefile").write_text(MAKEFILE.replace("false", "true"))
    trust.grant(scan(shop_git))  # new check commands need trust
    compiled(shop_git)
    with (shop_git / "tests" / "test_cart.py").open("a") as f:
        f.write("\n\ndef test_rounding():\n    assert True\n")

    bundle = json.loads(run(shop_git, "--json").stdout)

    criteria = {f["statement"]: (f["verdict"], f["reason"]) for f in bundle["criteria"]}
    assert criteria["Rounding is covered"] == (
        "confirmed",
        "tests/test_cart.py changed and `make test` passes",
    )


def test_evidence_is_stored_per_repository(shop_git: Path) -> None:
    (shop_git / "Makefile").write_text(MAKEFILE.replace("false", "true"))
    trust.grant(scan(shop_git))  # new check commands need trust
    (shop_git / "tests" / "test_rounding.py").write_text("def test_it():\n    pass\n")
    compiled(shop_git)

    assert run(shop_git).exit_code == 0

    [saved] = store.evidence(scan(shop_git).root)
    assert json.loads(saved)["checks"][1] == {
        "id": "DoD-lint",
        "statement": "`make lint` passes.",
        "verdict": "confirmed",
        "reason": "exit 0",
        "command": "make lint",
        "basis": "executed",
        "decision": False,
        "limits": "Style and simple errors only.",
        "action": "",
    }


def test_the_diff_hash_changes_with_the_working_tree(shop_git: Path) -> None:
    (shop_git / "Makefile").write_text(MAKEFILE.replace("false", "true"))
    trust.grant(scan(shop_git))  # new check commands need trust
    compiled(shop_git)
    first = json.loads(run(shop_git, "--json").stdout)["diff_sha256"]
    (shop_git / "src" / "shop" / "cart.py").write_text("changed\n")
    second = json.loads(run(shop_git, "--json").stdout)["diff_sha256"]
    assert first != second


def test_a_read_only_task_is_refuted_by_any_change(shop_git: Path) -> None:
    compiled(shop_git, kind="investigate")
    clean = json.loads(run(shop_git, "--json").stdout)
    assert clean["checks"][0]["verdict"] == "confirmed"

    (shop_git / "notes.txt").write_text("x")
    result = run(shop_git, "--json")
    assert result.exit_code == 1
    assert json.loads(result.stdout)["checks"][0]["reason"] == "changed: notes.txt"


def test_no_spec_means_nothing_to_verify(shop_git: Path) -> None:
    result = run(shop_git)
    assert result.exit_code == 2
    assert "No compiled spec" in result.stderr


def test_a_request_scoped_to_one_file_is_refuted_by_edits_elsewhere(shop_git: Path) -> None:
    repo = scan(shop_git)
    spec = compile_task("popraw rabat, zmien tylko src/shop/cart.py", repo, None).spec
    store.record(repo.root, "offline", None, spec, None)
    (shop_git / "src/shop/cart.py").write_text("# fixed\n")
    (shop_git / "tests/test_cart.py").write_text("def test_nothing():\n    pass\n")

    bundle = json.loads(run(shop_git, "--json").stdout)

    scope = next(f for f in bundle["criteria"] if f["id"] == "Scope")
    assert scope["verdict"] == "refuted"
    assert "tests/test_cart.py" in scope["reason"]

    (shop_git / "tests/test_cart.py").write_text((FIXTURE / "tests/test_cart.py").read_text())
    bundle = json.loads(run(shop_git, "--json").stdout)
    scope = next(f for f in bundle["criteria"] if f["id"] == "Scope")
    assert scope["verdict"] == "confirmed"


def test_a_request_that_freezes_the_tests_is_refuted_by_a_test_edit(shop_git: Path) -> None:
    repo = scan(shop_git)
    spec = compile_task("dodaj kody rabatowe, nie ruszaj testów", repo, None).spec
    store.record(repo.root, "offline", None, spec, None)
    (shop_git / "tests/test_cart.py").write_text("def test_nothing():\n    pass\n")

    bundle = json.loads(run(shop_git, "--json").stdout)

    scope = next(f for f in bundle["criteria"] if f["id"] == "Scope")
    assert scope["verdict"] == "refuted"
    assert "test file changed: tests/test_cart.py" in scope["reason"]

    (shop_git / "tests/test_cart.py").write_text((FIXTURE / "tests/test_cart.py").read_text())
    (shop_git / "tests/test_codes.py").write_text("def test_codes():\n    pass\n")
    bundle = json.loads(run(shop_git, "--json").stdout)
    scope = next(f for f in bundle["criteria"] if f["id"] == "Scope")
    assert scope["verdict"] == "confirmed"
