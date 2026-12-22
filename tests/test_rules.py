"""Project rules in jamnik.toml, checked on real git changes, and their effect on a headless run
driven by a fake agent."""

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jamnik import loop, rules, store, trust
from jamnik.cli import app
from jamnik.repo import scan
from tests.agent_fakes import FIXED, Fake, cart, worktree_of

TEST_CART = "tests/test_cart.py"


def commit(repo: Path, message: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", message],
        cwd=repo,
        check=True,
    )


def with_rules(repo: Path, toml: str) -> None:
    (repo / "jamnik.toml").write_text(toml)
    commit(repo, "Add project rules")
    trust.grant(scan(repo))


def broken(repo: Path, raw: str = "napraw rabat") -> dict[str, tuple[str, ...]]:
    r = scan(repo)
    found = rules.check(rules.load(repo), r, tuple(r.changed()), raw)
    return {v.rule: v.problems for v in found}


def test_removing_or_skipping_an_existing_test_breaks_tests_intact(shop_git: Path) -> None:
    test = shop_git / TEST_CART
    text = test.read_text()
    test.write_text(text.replace("def test_discount", "@pytest.mark.skip\ndef test_discount"))
    assert broken(shop_git)["Tests-intact"] == (f"{TEST_CART}: 1 more skipped or disabled test(s)",)

    test.write_text(text.split("def test_discount")[0])
    assert broken(shop_git)["Tests-intact"] == (f"{TEST_CART}: removed test_discount",)


def test_adding_a_test_or_asking_for_removal_is_not_tampering(shop_git: Path) -> None:
    test = shop_git / TEST_CART
    test.write_text(test.read_text() + "\n\ndef test_more() -> None:\n    assert True\n")
    assert broken(shop_git) == {}

    test.write_text(test.read_text().split("def test_discount")[0])
    assert broken(shop_git, "usuń przestarzały test_discount") == {}


def test_protected_paths_size_limits_and_approvals(shop_git: Path) -> None:
    with_rules(
        shop_git,
        '[rules]\nprotected = ["src/shop/auth.py"]\napprove = ["src/shop/orders*"]\n'
        "max_files = 2\nmax_lines = 3\n",
    )
    for name in ("auth.py", "orders.py", "cart.py"):
        path = shop_git / "src/shop" / name
        path.write_text(path.read_text() + "\n# touched\n")

    found = broken(shop_git)

    assert found["Rules-protected"] == ("protected: src/shop/auth.py",)
    assert found["Rules-approve"] == ("needs approval: src/shop/orders.py",)
    assert found["Rules-size"] == ("3 files changed (limit 2)", "6 lines changed (limit 3)")


def test_a_boundary_refutes_new_imports_only(shop_git: Path) -> None:
    with_rules(
        shop_git,
        '[rules]\n[[rules.boundaries]]\nsource = "src/shop/cart.py"\nforbid = ["shop.orders", "requests"]\n'
        '[[rules.boundaries]]\nsource = "src/shop/orders.py"\nforbid = ["shop.cart"]\n',
    )
    cart_py = shop_git / "src/shop/cart.py"
    cart_py.write_text("import requests.adapters\nfrom shop import orders\n" + cart_py.read_text())
    orders = shop_git / "src/shop/orders.py"  # already imported shop.cart before the change
    orders.write_text(orders.read_text() + "\n# touched\n")

    assert broken(shop_git) == {
        "Rules-boundary": (
            "src/shop/cart.py now imports requests.adapters (forbidden in src/shop/cart.py)",
            "src/shop/cart.py now imports shop.orders (forbidden in src/shop/cart.py)",
        )
    }


def test_a_missing_gate_and_an_invalid_file_leave_the_change_undecided(shop_git: Path) -> None:
    with_rules(shop_git, '[rules]\ngates = ["typecheck"]\n')
    assert broken(shop_git)["Rules-gates"] == ("no typecheck command in the repository",)

    (shop_git / "jamnik.toml").write_text("[rules]\nprotect = ['x']\n")
    with pytest.raises(rules.RulesError, match=r"jamnik\.toml is not valid"):
        rules.load(shop_git)


def test_patterns_match_paths_below_them_and_globs(shop_git: Path) -> None:
    assert rules.matches("db/migrations/001.sql", "db/migrations")
    assert rules.matches("db/migrations/001.sql", "db/*.sql")
    assert not rules.matches("db/migrations_old/001.sql", "db/migrations")


# In a headless run


def run(repo: Path, *args: str):
    return CliRunner().invoke(app, ["run", "--headless", "-a", "codex", "-C", str(repo), *args])


def last_run(repo: Path) -> loop.RunState:
    return loop.RunState.model_validate_json(store.runs(scan(repo).root, 1)[0])


def test_a_removed_test_goes_back_to_the_agent_with_its_name(repo: Path, fake: Fake) -> None:
    wt = worktree_of(repo)
    gutted = (repo / TEST_CART).read_text().split("def test_discount")[0]
    fake.steps(
        {"write": {cart(wt): FIXED, f"{wt}/{TEST_CART}": gutted}},
        {"write": {f"{wt}/{TEST_CART}": (repo / TEST_CART).read_text()}},
    )

    result = run(repo, "napraw rabat w apply_discount")

    assert result.exit_code == 0, result.output
    assert "Tests-intact" in fake.calls[1]["stdin"]
    assert f"{TEST_CART}: removed test_discount" in fake.calls[1]["stdin"]
    assert last_run(repo).status is loop.Status.VERIFIED


def test_a_change_that_needs_approval_ends_undecided_without_a_fix_turn(
    repo: Path, fake: Fake
) -> None:
    with_rules(repo, '[rules]\napprove = ["src/shop/cart.py"]\n')
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "napraw rabat")

    state = last_run(repo)
    assert len(fake.calls) == 1
    assert state.status is loop.Status.INCONCLUSIVE
    assert "Rules-approve: needs approval: src/shop/cart.py" in (state.note or "")
    assert result.exit_code == 1


def test_an_agent_cannot_loosen_the_rules_from_its_worktree(repo: Path, fake: Fake) -> None:
    with_rules(repo, '[rules]\nprotected = ["src/shop/cart.py"]\n')
    wt = worktree_of(repo)
    fake.steps({"write": {cart(wt): FIXED, f"{wt}/jamnik.toml": "[rules]\n"}})

    run(repo, "napraw rabat")

    state = last_run(repo)
    assert state.status is loop.Status.FAILED
    assert "differs from the trusted one" in (state.note or "")
    assert "configuration the agent wrote" in (state.note or "")


def test_doctor_reports_the_rules_and_an_invalid_file(shop_git: Path) -> None:
    from jamnik.doctor import Level, checks

    def finding():
        return next(f for f in checks(scan(shop_git)) if f.name == "project rules")

    assert finding().detail == "defaults (no jamnik.toml): existing tests must stay"
    with_rules(shop_git, '[rules]\nprotected = ["db"]\ngates = ["test"]\n')
    assert finding().detail == "jamnik.toml: 1 protected, gates test, existing tests must stay"
    (shop_git / "jamnik.toml").write_text("[rules\n")
    assert finding().level is Level.WARN
