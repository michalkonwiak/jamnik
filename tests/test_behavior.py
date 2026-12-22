"""The behavior inventory: the change's own tests, run against the code before the change, name
what the change adds. Checked on real git changes with the suite's own pytest."""

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jamnik import store
from jamnik.cli import app
from jamnik.compiler import compile_task
from jamnik.repo import scan
from tests.test_rules import TEST_CART, pytest_checks

CART = "src/shop/cart.py"


def verify(repo: Path, *args: str):
    r = scan(repo)
    spec = compile_task("dodaj rabat ilosciowy", r, None).spec
    store.record(r.root, "offline", None, spec, None)
    return CliRunner().invoke(app, ["verify", "-C", str(repo), *args])


def bundle(repo: Path) -> dict:
    result = verify(repo, "--json")
    return json.loads(result.stdout)


def edit(repo: Path, path: str, old: str, new: str) -> None:
    p = repo / path
    p.write_text(p.read_text().replace(old, new))


def test_tests_that_fail_before_the_change_name_what_it_adds(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = pytest_checks(shop_git, monkeypatch)
    edit(
        repo,
        CART,
        "        return sum(i.price_cents * i.quantity for i in self.items)",
        "        return sum(\n"
        "            i.price_cents * i.quantity * (95 if i.quantity >= 10 else 100) // 100\n"
        "            for i in self.items\n"
        "        )",
    )
    edit(
        repo,
        CART,
        "    return total_cents",
        "    percent = min(percent, 50)\n    return total_cents",
    )
    (repo / TEST_CART).write_text(
        (repo / TEST_CART).read_text() + "\n\ndef test_ten_units_get_five_percent_off() -> None:\n"
        "    cart = Cart()\n"
        '    cart.add(Item("a", 100, 10))\n'
        "    assert cart.subtotal_cents() == 950\n"
        "\n\nimport pytest\n\n\n"
        "@pytest.mark.parametrize('percent, out', [(10, 900), (80, 500)])\n"
        "def test_discount_is_capped_at_half(percent: int, out: int) -> None:\n"
        "    assert apply_discount(1000, percent) == out\n"
    )

    result = verify(repo)

    assert result.exit_code == 0, result.output
    assert (
        "new behavior (the change's own tests that fail before it):\n"
        f"  {TEST_CART}::test_ten_units_get_five_percent_off\n"
        f"  {TEST_CART}::test_discount_is_capped_at_half\n"
    ) in result.output
    assert "test_subtotal" not in result.output
    assert "test_discount\n" not in result.output


def test_a_test_file_that_cannot_load_before_the_change_is_all_new(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = pytest_checks(shop_git, monkeypatch)
    (repo / CART).write_text(
        (repo / CART).read_text() + "\n\ndef shipping_cents(total_cents: int) -> int:\n"
        "    return 0 if total_cents >= 10000 else 999\n"
    )
    (repo / "tests/test_shipping.py").write_text(
        "from shop.cart import shipping_cents\n\n\n"
        "def test_large_orders_ship_free() -> None:\n"
        "    assert shipping_cents(10000) == 0\n"
    )

    behavior = bundle(repo)["behavior"]

    assert behavior["tests"] == []
    assert behavior["modules"] == ["tests/test_shipping.py"]


def test_tests_that_pass_before_the_change_show_no_new_behavior(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = pytest_checks(shop_git, monkeypatch)
    edit(
        repo,
        CART,
        "total_cents - total_cents * percent // 100",
        "total_cents * (100 - percent) // 100",
    )
    (repo / TEST_CART).write_text(
        (repo / TEST_CART).read_text()
        + "\n\ndef test_no_discount() -> None:\n    assert apply_discount(1000, 0) == 1000\n"
    )

    result = verify(repo)

    assert "new behavior: none; the changed tests pass before the change too" in (result.output)


def test_a_change_without_tests_says_its_behavior_is_not_determined(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = pytest_checks(shop_git, monkeypatch)
    edit(
        repo,
        CART,
        "    return total_cents",
        "    percent = min(percent, 50)\n    return total_cents",
    )

    behavior = bundle(repo)["behavior"]

    assert behavior == {
        "tests": None,
        "modules": [],
        "note": "no test changed, so no test shows what the change adds",
    }


def test_a_change_to_docs_only_has_no_behavior_to_report(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = pytest_checks(shop_git, monkeypatch)
    edit(repo, "AGENTS.md", "", "More notes.\n")

    assert bundle(repo)["behavior"] is None


def test_the_inventory_leaves_the_tree_and_its_worktrees_as_they_were(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = pytest_checks(shop_git, monkeypatch)
    edit(repo, CART, "// 100", "// 50")
    edit(repo, TEST_CART, "== 900", "== 800")

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=repo, capture_output=True, text=True, check=True
        ).stdout

    status = git("status", "--porcelain", "--untracked-files=no")

    behavior = bundle(repo)["behavior"]

    assert behavior["tests"] == [f"{TEST_CART}::test_discount"]
    assert git("status", "--porcelain", "--untracked-files=no") == status
    assert len(git("worktree", "list").splitlines()) == 1
    assert (repo / CART).read_text().count("// 50") == 1
