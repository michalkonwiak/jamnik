"""One conversation over several turns: follow-ups, another mode, the step from an answer to a
change, and a turn that was cut off. The agents are fakes; `test_codex_contract.py` checks the
same steps with the real Codex CLI and a scripted model."""

import re
from pathlib import Path

import pytest

from jamnik import loop, memory
from jamnik.ir import Mode
from jamnik.repo import scan
from tests.agent_fakes import FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client
from tests.test_modes import cli, last_run
from tests.test_tree import git

ANSWER = "In src/shop/cart.py, apply_discount ignores the percent. Subtract it."


def analysed(repo: Path, fake: Fake, agent: str = "codex", **first: object) -> loop.RunState:
    wt = str(loop.worktree_root() / f"{repo.name}-2")
    fake.steps({"message": ANSWER} | first, {"write": {cart(wt): FIXED}, "tokens": 50})
    cli(repo, "ask", "why is the discount wrong?", "-a", agent)
    return last_run(repo)


def test_a_change_goes_on_from_the_conversation_that_found_it(repo: Path, fake: Fake) -> None:
    first = analysed(repo, fake)

    result = cli(repo, "run", "--from-run", str(first.id), "-a", "codex")

    run = last_run(repo)
    assert run.id != first.id, "a change is a run of its own"
    assert run.isolated
    assert run.basis
    assert (run.basis.run_id, run.basis.session) == (first.id, "th-1")
    assert "goes on from its conversation" in result.output
    asked = fake.calls[1]
    assert "th-1" in asked["argv"]
    assert ANSWER not in asked["stdin"], "the conversation already holds it"
    assert "instead of exploring again" in asked["stdin"]
    assert Path(asked["cwd"]).resolve() == Path(run.worktree).resolve()
    assert run.bundle, "the change is checked like any other"


def test_the_change_does_not_pay_for_the_tokens_of_the_answer(repo: Path, fake: Fake) -> None:
    first = analysed(repo, fake, tokens=700)
    cli(repo, "run", "--from-run", str(first.id), "-a", "codex")
    # The fake reports a forked session as the real CLI does: with all that came before.
    assert (first.tokens, last_run(repo).tokens) == (710, 50)


@pytest.mark.parametrize(
    ("agent", "flags"), [("claude", []), ("codex", ["--no-carry"])], ids=["claude", "fresh"]
)
def test_without_its_conversation_the_change_gets_the_text_of_the_answer(
    repo: Path, fake: Fake, agent: str, flags: list[str]
) -> None:
    first = analysed(repo, fake)
    cli(repo, "run", "--from-run", str(first.id), "-a", agent, *flags)
    asked = fake.calls[1]
    assert "th-1" not in asked["argv"]
    assert ANSWER in asked["stdin"]
    assert "why is the discount wrong?" in asked["stdin"]


def test_a_long_conversation_is_not_carried_along(
    repo: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = analysed(repo, fake)
    monkeypatch.setattr(loop, "CARRY_TOKENS", 10)
    cli(repo, "run", "--from-run", str(first.id), "-a", "codex")
    basis = last_run(repo).basis
    assert basis
    assert basis.session is None


def test_the_agent_hears_which_files_changed_since_the_answer(repo: Path, fake: Fake) -> None:
    (repo / "src/shop/orders.py").write_text("# as analysed\n")
    first = analysed(repo, fake)
    (repo / "src/shop/auth.py").write_text("# after the answer\n")

    cli(repo, "run", "--from-run", str(first.id), "-a", "codex")

    said = re.search(r"read them again: (.*)", fake.calls[1]["stdin"])
    assert said
    assert said[1] == "src/shop/auth.py"


def test_an_answer_never_turns_into_a_change_by_itself(repo: Path, fake: Fake) -> None:
    first = analysed(repo, fake)
    for mode in ("implement", "autopilot"):
        refused = cli(repo, "runs", "reply", str(first.id), "do it", "--mode", mode)
        assert "can only ask, investigate, plan, or review" in " ".join(refused.output.split())
    assert len(fake.calls) == 1
    assert "jamnik run --from-run 1" in cli(repo, "runs", "show", "1").output


def test_a_follow_up_may_ask_for_a_plan_in_the_same_session(repo: Path, fake: Fake) -> None:
    analysed(repo, fake)
    fake.steps({"message": ANSWER}, {"message": "1. Fix it."})
    cli(repo, "runs", "reply", "1", "how would you do it?", "--mode", "plan")

    run = last_run(repo)
    assert (run.id, run.mode) == (1, Mode.PLAN)
    assert [x.answer for x in run.exchanges] == [ANSWER, "1. Fix it."]
    asked = fake.calls[1]
    assert asked["argv"][:2] == ["exec", "resume"]
    assert asked["stdin"].startswith("how would you do it?")
    assert "For this reply:" in asked["stdin"]


def test_a_follow_up_records_the_code_as_it_is_now(repo: Path, fake: Fake) -> None:
    analysed(repo, fake)
    fake.steps({"message": "One."}, {"message": "Two."})
    (repo / "src/shop/auth.py").write_text("# since\n")
    cli(repo, "runs", "reply", "1", "and now?")
    code = last_run(repo).tree
    assert code
    assert code.changed == ["src/shop/auth.py"]


def test_a_first_turn_that_was_cut_off_goes_on_in_its_session(repo: Path, fake: Fake) -> None:
    wt = worktree_of(repo)
    fake.steps({"message": "Done.", "write": {cart(wt): FIXED}})
    cli(repo, "run", "--headless", "napraw rabat w apply_discount", "-a", "codex")
    done = last_run(repo)
    # What a killed process leaves: its checkpoint from the middle of the first turn.
    cut = done.model_copy(
        update={
            "phase": loop.Phase.EXECUTE,
            "status": loop.Status.RUNNING,
            "commit": None,
            "bundle": None,
        }
    )
    loop.save(cut)

    cli(repo, "run", "--resume", "1")

    asked = fake.calls[1]
    assert asked["argv"][:2] == ["exec", "resume"]
    assert asked["stdin"] == loop.CONTINUE


def test_what_the_agent_said_last_shows_while_it_is_quiet(
    repo: Path, fake: Fake, client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    def said(text: str) -> dict[str, object]:
        return {"type": "item.completed", "item": {"type": "agent_message", "text": text}}

    fake.steps({"stream": [said("First."), said("Then this.")], "hang": 20})
    compiled = client.call("compile", repo=str(repo), request="is the cart right?", mode="ask")
    started = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )
    params = {"repo": str(repo), "run_id": started["run_id"]}

    def shown() -> str:
        live = client.call("runs.show", **params)["live"]
        return live["says"] if live else ""

    client.wait(lambda: shown() == "Then this.")
    client.call("runs.cancel", **params)


def test_the_script_around_a_command_is_not_listed_as_something_done(
    repo: Path, fake: Fake
) -> None:
    # As Codex 0.179.0 reported a real session on 2026-12-22: the command, then its wrapper.
    command = {"type": "command_execution", "command": "ls", "aggregated_output": "src\n"}
    fake.steps(
        {
            "stream": [
                {"type": "item.completed", "item": command | {"exit_code": 0}},
                {"type": "item.completed", "item": {"type": "tool_call"}},
            ],
            "message": "Yes.",
        }
    )
    cli(repo, "ask", "is the cart ok?", "-a", "codex")
    assert [a.label for a in last_run(repo).actions] == ["ls"]


def test_a_front_end_carries_an_answer_out(repo: Path, fake: Fake, client: Client) -> None:
    first = analysed(repo, fake)
    compiled = client.call(
        "compile",
        repo=str(repo),
        request="Make the changes this answer recommends.",
        mode="implement",
        basis_run=first.id,
    )
    assert "src/shop/cart.py" in str(compiled["spec"]), "found in the answer it builds on"
    assert ANSWER not in compiled["spec"]["raw"]


def test_facts_are_shared_between_the_worktrees_of_a_project(repo: Path) -> None:
    other = repo.parent / "other"
    git(repo, "worktree", "add", "-q", "--detach", str(other))
    memory.add(scan(repo), "Prices are in cents.")
    assert [f.claim for f in memory.listing(scan(other))] == ["Prices are in cents."]
