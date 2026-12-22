"""What a run may spend: proposed from the task and from earlier runs, capped and chosen by the
user, and honest about what the agent CLI can hold to."""

from pathlib import Path

import pytest

from jamnik import budget, config, store
from jamnik.budget import Caps, propose
from jamnik.compiler import compile_task
from jamnik.ir import Mode
from jamnik.repo import scan
from tests.agent_fakes import Fake
from tests.protocol_client import Client
from tests.test_modes import call, cli, last_run


def ran(repo: Path, tokens: int, mode: str = "ask", agent: str = "codex") -> None:
    run_id = store.new_run(scan(repo).root)
    state = f'{{"tokens": {tokens}, "mode": "{mode}", "agent": "{agent}"}}'
    store.save_run(run_id, "answered", state)


def test_the_figure_follows_the_task_and_says_why(shop_git: Path) -> None:
    repo = scan(shop_git)
    question = propose(Mode.ASK, "codex", repo)
    risky = compile_task("add a migration that drops the orders table", repo, None).spec
    change = propose(Mode.IMPLEMENT, "codex", repo, risky, "high")
    assert question.tokens < change.tokens
    assert any("small project" in b for b in question.basis)
    assert any("high-risk" in b for b in change.basis)
    assert any("reasoning effort" in b for b in change.basis)


def test_enough_earlier_runs_replace_the_estimate(shop_git: Path) -> None:
    repo = scan(shop_git)
    for tokens in (200_000, 210_000, 190_000, 220_000):
        ran(shop_git, tokens)
    ran(shop_git, 9_000_000, mode="implement")
    ran(shop_git, 9_000_000, agent="claude")
    assert propose(Mode.ASK, "codex", repo).runs == 0

    ran(shop_git, 205_000)

    proposal = propose(Mode.ASK, "codex", repo)
    assert proposal.runs == 5
    assert proposal.tokens == 300_000
    assert "last 5 runs" in proposal.basis[0]


def test_history_cannot_switch_the_guard_off(shop_git: Path) -> None:
    for _ in range(6):
        ran(shop_git, 50_000_000)
    most = budget.CEILING * budget.START[Mode.ASK]
    assert propose(Mode.ASK, "codex", scan(shop_git)).tokens == most


def test_the_users_caps_hold_until_the_user_chooses_for_one_run(shop_git: Path) -> None:
    repo = scan(shop_git)
    config.save(None, config.ModelSettings(caps=Caps(max_tokens=100_000, max_context=50_000)))
    config.save(repo.root, config.ModelSettings(caps=Caps(max_tokens=80_000)))
    caps = config.caps(repo.root)
    assert caps == Caps(max_tokens=80_000, max_context=50_000)
    assert propose(Mode.ASK, "codex", repo, caps=caps).tokens == 80_000
    chosen = propose(Mode.ASK, "codex", repo, caps=caps, chosen=Caps(max_tokens=900_000))
    assert (chosen.tokens, chosen.context) == (900_000, 50_000)
    assert chosen.basis == ["Chosen for this run"]


def test_a_cost_limit_codex_cannot_hold_to_stops_the_run_from_starting(
    repo: Path, fake: Fake
) -> None:
    result = cli(repo, "run", "--headless", "napraw rabat", "-a", "codex", "--max-usd", "1")
    assert result.exit_code == 2
    assert "Codex reports no cost" in " ".join(result.output.replace("│", " ").split())
    assert fake.calls == []


def test_a_conversation_limit_stops_claude_inside_a_turn_and_needs_a_larger_one_to_go_on(
    repo: Path, fake: Fake
) -> None:
    fake.steps(
        {
            "stream": [
                *call(1, new=15_000, cached=0, tool="a.py"),
                *call(2, new=10_000, cached=15_000, tool="b.py"),
                *call(3, new=10_000, cached=25_000, tool="c.py"),
            ],
            "hang": 20,
        },
        {"message": "It is right."},
    )
    cli(repo, "ask", "is the cart ok?", "-a", "claude", "--max-context", "20000")
    run = last_run(repo)
    assert (run.status, run.stopped_by) == ("over_budget", "context")

    refused = cli(repo, "runs", "reply", "1")
    assert "allow a larger one" in refused.output
    cli(repo, "runs", "reply", "1", "--max-context", "60000")

    assert last_run(repo).message == "It is right."
    assert last_run(repo).limits.max_context == 60_000


def test_the_run_goes_on_with_the_amount_the_user_allows(repo: Path, fake: Fake) -> None:
    fake.steps({"tokens": 700, "message": "One."}, {"tokens": 50, "message": "Two."})
    cli(repo, "ask", "is the cart ok?", "-a", "codex", "--max-tokens", "500")
    cli(repo, "runs", "reply", "1", "and now?", "--max-tokens", "300")
    run = last_run(repo)
    assert run.limits.max_tokens == 300
    assert run.budget_spent == 50
    assert run.limits.basis == ["Chosen when the run went on"]


def test_a_front_end_gets_the_proposal_with_what_each_limit_can_do(
    repo: Path, client: Client
) -> None:
    codex = client.call("budget.propose", repo=str(repo), mode="ask", agent="codex")
    assert {h["limit"]: h["stop"] for h in codex["holds"]} == {
        "tokens": "between",
        "usd": "never",
        "context": "cli",
    }
    assert codex["tokens"] > 0


@pytest.mark.parametrize("args", [["--max-context", "5"], ["--max-tokens", "0"]])
def test_a_limit_that_makes_no_sense_is_refused(repo: Path, args: list[str]) -> None:
    assert cli(repo, "limits", *args).exit_code == 2
