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
