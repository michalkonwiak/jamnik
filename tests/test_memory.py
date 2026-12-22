import shutil
from pathlib import Path

from typer.testing import CliRunner

from jamnik import memory
from jamnik.cli import app
from jamnik.compiler import compile_task
from jamnik.repo import scan
from tests.test_compiler import FakeBackend, draft

QUESTION = "Which rounding mode should discounts use?"


def cli(repo: Path, *args: str):
    return CliRunner().invoke(app, ["memory", *args, "-C", str(repo)])


def memory_facts(repo: Path, raw: str = "popraw zaokrąglanie rabatów") -> dict[str, str]:
    spec = compile_task(raw, scan(repo), None).spec
    return {f.id: f.claim for f in spec.facts if f.id.startswith("M")}


def test_an_answer_reaches_compiles_only_after_it_is_confirmed(shop: Path) -> None:
    candidate = memory.propose(scan(shop), QUESTION, "half up, to whole cents")
    assert candidate is not None

    assert memory_facts(shop) == {}
    assert cli(shop, "confirm", str(candidate.id)).exit_code == 0
    assert memory_facts(shop) == {"M1": f"{QUESTION} half up, to whole cents"}


def test_the_same_answer_twice_promotes_itself_and_the_log_says_why(shop: Path) -> None:
    memory.propose(scan(shop), QUESTION, "half up")
    memory.propose(scan(shop), QUESTION, "half up")

    assert list(memory_facts(shop).values()) == [f"{QUESTION} half up"]
    assert "promote: the same answer recurred" in cli(shop, "log").output


def test_a_rejected_answer_does_not_come_back_when_it_recurs(shop: Path) -> None:
    m = memory.propose(scan(shop), QUESTION, "half up")
    assert m is not None
    cli(shop, "reject", str(m.id))
    memory.propose(scan(shop), QUESTION, "half up")

    assert memory_facts(shop) == {}


def test_any_change_can_be_reverted(shop: Path) -> None:
    added = memory.add(scan(shop), "Discounts round half up to whole cents")
    forgotten = memory.forget(scan(shop), added.id)
    assert memory_facts(shop) == {}
    [event, *_] = memory.events(scan(shop))
    assert event.after == forgotten

    assert cli(shop, "revert", str(event.id)).exit_code == 0
    assert list(memory_facts(shop).values()) == ["Discounts round half up to whole cents"]


def test_a_fact_pinned_to_a_file_goes_stale_when_the_file_changes(shop: Path) -> None:
    result = cli(
        shop, "add", "Discounts round down in apply_discount", "--source", "src/shop/cart.py"
    )
    assert result.exit_code == 0, result.output
    assert len(memory_facts(shop)) == 1

    with (shop / "src/shop/cart.py").open("a") as f:
        f.write("\n# changed\n")

    assert memory_facts(shop) == {}
    assert "stale" in cli(shop, "list").output
    assert cli(shop, "repin", "1").exit_code == 0
    assert len(memory_facts(shop)) == 1


def test_credentials_are_never_stored(shop: Path) -> None:
    result = cli(shop, "add", "The staging key is sk-live0123456789abcdef")

    assert result.exit_code == 2
    assert memory.listing(scan(shop), include_inactive=True) == []
    assert memory.propose(scan(shop), "Which token?", "ghp_abcdefghijklmnop1234") is None


def test_repository_memories_stay_in_their_repository(shop: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    shutil.copytree(shop, other)
    memory.add(scan(shop), "Discounts round half up in this shop")
    memory.add(scan(shop), "Rabaty opisuj po polsku w commitach", user=True)

    assert list(memory_facts(other).values()) == ["Rabaty opisuj po polsku w commitach"]
    assert len(memory_facts(shop)) == 2


def test_a_constraint_may_cite_a_memory_and_use_only_its_numbers(shop: Path) -> None:
    memory.add(scan(shop), "Discounts above 50 percent need a manager code")
    constraints = [
        {"text": "Discounts above 50 percent need a manager code", "fact": "M1"},
        {"text": "Discounts above 70 percent need a manager code", "fact": "M1"},
    ]
    backend = FakeBackend(draft(constraints=constraints))

    spec = compile_task("popraw rabaty przy 33%", scan(shop), backend).spec

    from_memory = [r.text for r in spec.requirements if getattr(r.origin, "fact", None) == "M1"]
    assert from_memory == ["Discounts above 50 percent need a manager code"]
    assert any(d.code == "J008" and "70" in d.message for d in spec.diagnostics)
    assert "M1: Discounts above 50 percent need a manager code" in backend.prompts[0]


def test_an_answer_goes_stale_when_what_it_names_disappears(shop: Path) -> None:
    # Answers carry no pinned file; what they name is all JAMNIK can check them against.
    answer = "use `apply_discount` in src/shop/cart.py and run `make test`"
    (shop / "Makefile").write_text("test:\n\ttrue\n")
    fact = memory.propose(scan(shop), "Where do discounts live?", answer)
    assert fact is not None
    memory.confirm(scan(shop), fact.id)
    assert fact.refs == [
        "symbol:apply_discount",
        "command:make test",
        "path:src/shop/cart.py",
    ]
    asked = "gdzie są rabaty discounts"
    assert memory_facts(shop, asked)

    def rename(old: str, new: str) -> None:
        for path in shop.rglob("*.py"):
            path.write_text(path.read_text().replace(old, new))

    rename("apply_discount", "discounted")

    assert memory_facts(shop, asked) == {}
    listed = " ".join(cli(shop, "list").output.split())
    assert "no longer has the identifier `apply_discount`" in listed

    rename("discounted", "apply_discount")
    (shop / "Makefile").write_text("check:\n\ttrue\n")
    assert "the command `make test`" in (memory.staleness(scan(shop), fact) or "")


def test_names_that_never_existed_do_not_make_a_fact_stale(shop: Path) -> None:
    fact = memory.add(scan(shop), "we plan to add src/shop/returns.py with `refund_order`")
    assert fact.refs == []
    assert memory.staleness(scan(shop), fact) is None


def test_repin_accepts_the_repository_as_it_is_now(shop: Path) -> None:
    fact = memory.add(scan(shop), "orders use `order_total_cents`")
    orders = shop / "src/shop/orders.py"
    orders.write_text(orders.read_text().replace("order_total_cents", "order_total"))
    assert memory.is_stale(scan(shop), fact)

    repinned = memory.repin(scan(shop), fact.id)

    assert repinned.refs == []
    assert not memory.is_stale(scan(shop), repinned)


def test_facts_stored_before_references_were_kept_get_them_on_first_read(shop: Path) -> None:
    from jamnik import store

    fact = memory.add(scan(shop), "orders use `order_total_cents`")
    with store.connect() as conn:
        conn.execute("UPDATE memory SET refs = NULL WHERE id = ?", (fact.id,))

    [listed] = [m for m in memory.listing(scan(shop)) if m.id == fact.id]

    assert listed.refs == ["symbol:order_total_cents"]


def test_doctor_reports_stale_facts_and_dead_names_in_agent_docs(shop: Path) -> None:
    from jamnik.doctor import checks

    (shop / "AGENTS.md").write_text(
        "Run `make lint` before committing. Money lives in src/shop/money.py.\n"
    )
    fact = memory.add(scan(shop), "orders use `order_total_cents`")
    orders = shop / "src/shop/orders.py"
    orders.write_text(orders.read_text().replace("order_total_cents", "order_total"))
    for path in shop.rglob("test_*.py"):
        path.write_text(path.read_text().replace("order_total_cents", "order_total"))

    found = {f.name: f for f in checks(scan(shop))}

    docs = found["agent instructions"].detail
    assert "`make lint`" in docs
    assert "`src/shop/money.py`" in docs
    assert f"#{fact.id}" in found["memory"].detail


def test_doctor_does_not_flag_names_that_resolve_below_the_root_or_in_a_subpackage(
    shop: Path,
) -> None:
    from jamnik.doctor import checks

    (shop / "web").mkdir()
    (shop / "web/package.json").write_text('{"scripts": {"tauri": "tauri", "test": "vitest"}}')
    (shop / "web/src-tauri").mkdir()
    (shop / "web/src-tauri/tauri.conf.json").write_text("{}")
    (shop / "AGENTS.md").write_text(
        "Totals live in `cart.py` and src/shop/orders.py. In web/, run `pnpm install`, "
        "`pnpm run tauri build --config src-tauri/tauri.conf.json`, `npm test`, `pnpm vitest`, "
        "and `npm ci`. Deploy with `pnpm run deploy` and check `make release`; the old "
        "src/shop/basket.py is gone.\n"
    )
    (shop / "CLAUDE.md").symlink_to("AGENTS.md")

    reports = [f for f in checks(scan(shop)) if f.name == "agent instructions"]

    assert len(reports) == 1, [r.detail for r in reports]
    detail = reports[0].detail
    assert "`pnpm run deploy`" in detail
    assert "`make release`" in detail
    assert "`src/shop/basket.py`" in detail
    for fine in (
        "cart.py",
        "orders.py",
        "pnpm install",
        "pnpm run tauri",
        "tauri.conf.json",
        "npm test",
        "pnpm vitest",
        "npm ci",
    ):
        assert fine not in detail, fine
