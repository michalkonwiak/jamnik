"""Runs that are not a change: answers, checks, and the budget that stops any of them. The agent
is a fake CLI that prints the same event stream Claude Code does."""

import subprocess
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jamnik import loop, store, trust, usage
from jamnik.cli import app
from jamnik.repo import scan
from tests.agent_fakes import FIXED, MAKEFILE, Fake, cart, worktree_of
from tests.protocol_client import Client


def cli(repo: Path, *args: str):
    return CliRunner().invoke(app, [*args, "-C", str(repo)])


def last_run(repo: Path) -> loop.RunState:
    return loop.RunState.model_validate_json(store.runs(scan(repo).root, 1)[0])


def branches(repo: Path) -> str:
    return loop.git(repo, "branch", "--list", "jamnik/*")


def call(n: int, *, new: int, cached: int, out: int = 100, tool: str | None = None) -> list[dict]:
    """One model call as Claude Code streams it: a line per content block, the usage repeated."""
    usage = {
        "input_tokens": 2,
        "cache_creation_input_tokens": new,
        "cache_read_input_tokens": cached,
        "output_tokens": out,
    }
    message = {"id": f"msg_{n}", "usage": usage}
    lines: list[dict] = [{"type": "text", "text": f"Step {n}."}]
    if tool:
        lines.append({"type": "tool_use", "id": f"t{n}", "name": "Read", "input": {"path": tool}})
    out_lines = [{"type": "assistant", "message": message | {"content": [b]}} for b in lines]
    if tool:
        result = {"type": "tool_result", "tool_use_id": f"t{n}", "content": "x" * 400}
        out_lines.append({"type": "user", "message": {"content": [result]}})
    return out_lines


def test_a_question_is_answered_in_place_without_a_worktree_or_checks(
    repo: Path, fake: Fake
) -> None:
    (repo / "src/shop/cart.py").write_text(FIXED)  # not committed: the question is about it
    answer = "It is fine.\n" + "Detail. " * 400
    fake.steps({"message": answer})

    result = cli(repo, "ask", "is the cart ok? if not what can i do")

    assert result.exit_code == 0, result.output
    state = last_run(repo)
    assert state.status is loop.Status.ANSWERED
    assert Path(state.worktree) == scan(repo).root
    assert not branches(repo)
    assert state.bundle is None
    assert state.message == answer.strip()
    assert answer.strip() in result.stdout
    assert "take it" not in result.output
    (asked,) = fake.calls
    assert Path(asked["cwd"]).resolve() == repo.resolve()
    assert (repo / "src/shop/cart.py").read_text() == FIXED


def test_the_prompt_of_a_question_is_the_question_and_a_short_contract(
    repo: Path, fake: Fake
) -> None:
    fake.steps({"message": "Yes."})
    cli(
        repo,
        "ask",
        "is this ui good? if not what can i do to make this ui look better",
        "-a",
        "claude",
    )

    (asked,) = fake.calls
    assert "what can i do to make this ui look better" in asked["stdin"]
    assert len(asked["stdin"]) < 500
    for noise in ("Definition of Done", "Languages", "test per acceptance", "matches"):
        assert noise not in asked["stdin"]


def test_a_read_only_agent_gets_no_tool_to_edit_with_and_no_way_to_read_secrets(
    repo: Path, fake: Fake
) -> None:
    fake.steps({"message": "Yes."})
    for agent in ("claude", "codex"):
        cli(repo, "ask", "is the cart ok?", "-a", agent)

    claude, codex = (c["argv"] for c in fake.calls)
    assert claude[claude.index("--tools") + 1] == "Read,Glob,Grep,Bash"
    assert claude[claude.index("--permission-mode") + 1] == "default"
    denied = claude[claude.index("--disallowedTools") :]
    assert {"Edit", "Write", "Read(**/.env)", "Read(**/*.pem)"} <= set(denied)
    profile = next(a for a in codex if a.startswith("permissions.jamnik="))
    assert '":workspace_roots"={"."="read"' in profile
    assert "write" not in profile


def test_a_question_needs_trust_but_not_git(shop: Path, fake: Fake) -> None:
    fake.steps({"message": "Yes."})
    assert cli(shop, "ask", "is the cart ok?").exit_code == 0

    trust.revoke(scan(shop))
    assert cli(shop, "ask", "is the cart ok?").exit_code != 0
    assert len(fake.calls) == 1


def test_a_follow_up_goes_to_the_same_session_and_keeps_both_answers(
    repo: Path, fake: Fake
) -> None:
    fake.steps({"message": "Yes."}, {"message": "Because of rounding."})
    cli(repo, "ask", "is the cart ok?", "-a", "codex")

    result = cli(repo, "runs", "reply", "1", "why", "though")

    assert result.exit_code == 0, result.output
    second = fake.calls[1]
    assert second["argv"][:2] == ["exec", "resume"]
    assert second["stdin"] == "why though"
    assert 'default_permissions="jamnik"' in second["argv"]
    assert [(e.question, e.answer) for e in last_run(repo).exchanges] == [
        ("is the cart ok?", "Yes."),
        ("why though", "Because of rounding."),
    ]


def test_an_answer_that_never_came_is_a_failure(repo: Path, fake: Fake) -> None:
    fake.steps({"message": ""})
    assert cli(repo, "ask", "is the cart ok?").exit_code == 1
    assert last_run(repo).status is loop.Status.FAILED


def test_dropping_an_answer_leaves_the_checkout_alone(repo: Path, fake: Fake) -> None:
    fake.steps({"message": "Yes."})
    cli(repo, "ask", "is the cart ok?")

    assert cli(repo, "runs", "take", "1").exit_code == 1
    assert cli(repo, "runs", "drop", "1").exit_code == 0
    assert (repo / "src/shop/cart.py").exists()
    assert loop.git(repo, "status", "--porcelain") == ""


def test_verify_mode_runs_the_checks_on_the_checkout_and_calls_no_model(
    repo: Path, fake: Fake
) -> None:
    failing = cli(repo, "run", "--headless", "odpal testy")
    assert failing.exit_code == 1
    assert "1 failed, 2 passed." in failing.output
    assert last_run(repo).status is loop.Status.REFUTED

    (repo / "src/shop/cart.py").write_text(FIXED)
    passing = cli(repo, "run", "--headless", "odpal testy")

    assert passing.exit_code == 0, passing.output
    assert last_run(repo).status is loop.Status.VERIFIED
    assert "All checks pass (3)." in passing.output
    assert "no model was called" in passing.output
    assert fake.calls == []
    assert usage.of_run(last_run(repo)) is None


def test_a_change_run_that_changes_nothing_ends_without_checks_or_a_worktree(
    repo: Path, fake: Fake
) -> None:
    fake.steps({"message": "The rounding is already right: see cart.py:4."})

    result = cli(repo, "run", "--headless", "napraw rabat")

    state = last_run(repo)
    assert (state.status, state.closed) == (loop.Status.NO_CHANGE, loop.Closed.EMPTY)
    assert state.bundle is None
    assert "already right" in result.stdout
    assert "take it" not in result.output
    assert not Path(state.worktree).exists()
    assert not branches(repo)


def test_autopilot_reviews_and_gets_more_rounds(repo: Path, fake: Fake) -> None:
    fake.steps(
        {"write": {cart(worktree_of(repo)): FIXED}},
        {"output": {"approve": True, "findings": []}},
    )
    result = cli(repo, "run", "--headless", "--mode", "autopilot", "napraw rabat")

    assert result.exit_code == 0, result.output
    state = last_run(repo)
    assert state.reviewed
    assert state.limits.max_rounds == 4
    assert "Settle the plan" in fake.calls[0]["stdin"]


def test_tokens_are_counted_once_per_model_call(repo: Path, fake: Fake) -> None:
    stream = [
        *call(1, new=20_000, cached=0, tool="a.css"),
        *call(2, new=70_000, cached=20_000, tool="b.py"),
        *call(3, new=1_000, cached=90_000),
    ]
    whole = {
        "opus": {
            "inputTokens": 6,
            "outputTokens": 300,
            "cacheReadInputTokens": 110_000,
            "cacheCreationInputTokens": 91_000,
        }
    }
    fake.steps({"stream": stream, "modelUsage": whole, "message": "Done."})

    result = cli(repo, "ask", "is the cart ok?", "-a", "claude")

    spend = usage.of_run(last_run(repo))
    assert spend is not None
    assert spend.processed == 201_306
    assert (spend.fresh_input, spend.cached_input, spend.output) == (91_006, 110_000, 300)
    assert spend.fresh_input + (spend.cached_input or 0) + spend.output == spend.processed
    assert (spend.requests, spend.peak_context) == (3, 91_002)
    assert any("Read a.css: about 70k tokens" in c for c in spend.causes)
    assert "3 model calls" in result.output


def test_the_budget_stops_a_turn_between_model_calls_and_the_run_can_go_on(
    repo: Path, fake: Fake
) -> None:
    stream = [
        *call(1, new=20_000, cached=0, tool="a.css"),
        *call(2, new=70_000, cached=20_000, tool="b.py"),
    ]
    fake.steps(
        {"stream": stream, "hang": 20, "message": "never sent"}, {"message": "Here is what I have."}
    )

    result = cli(repo, "ask", "is the cart ok?", "-a", "claude", "--max-tokens", "50000")

    assert result.exit_code == 1
    state = last_run(repo)
    assert state.status is loop.Status.OVER_BUDGET
    assert state.tokens == 110_204
    assert state.message == "Step 2."
    assert "not your plan's limit" in result.output

    assert cli(repo, "runs", "reply", "1").exit_code == 0
    state = last_run(repo)
    assert state.status is loop.Status.ANSWERED
    assert fake.calls[1]["argv"][-2:] == ["--resume", "sess-1"]


def test_a_call_that_crosses_the_budget_but_finishes_keeps_its_answer(
    repo: Path, fake: Fake
) -> None:
    fake.steps({"stream": call(1, new=90_000, cached=0), "message": "All of it."})
    cli(repo, "ask", "is the cart ok?", "-a", "claude", "--max-tokens", "50000")
    assert last_run(repo).status is loop.Status.ANSWERED


def test_a_change_stopped_by_its_budget_continues_in_its_worktree(repo: Path, fake: Fake) -> None:
    stream = [*call(1, new=60_000, cached=0, tool="a.css")]
    fake.steps(
        {"stream": stream, "hang": 20}, {"write": {cart(worktree_of(repo)): FIXED}, "message": "ok"}
    )
    args = ("run", "--headless", "-a", "claude", "--max-tokens", "50000", "napraw rabat")
    assert cli(repo, *args).exit_code == 1

    assert cli(repo, "runs", "reply", "1").exit_code == 0
    assert last_run(repo).status is loop.Status.VERIFIED


def test_a_branch_left_by_an_older_store_does_not_block_a_run(repo: Path, fake: Fake) -> None:
    subprocess.run(["git", "branch", "jamnik/run-1"], cwd=repo, check=True)
    fake.steps({"message": "Nothing to do."})
    assert cli(repo, "run", "--headless", "napraw rabat").exit_code == 1
    state = last_run(repo)
    assert (state.id, state.branch) == (1, "jamnik/run-1-2")
    assert state.status is loop.Status.NO_CHANGE


def test_a_run_that_cannot_start_leaves_no_record(shop: Path, fake: Fake) -> None:
    subprocess.run(["git", "init", "-q"], cwd=shop, check=True)  # no commit yet
    (shop / "Makefile").write_text(MAKEFILE)
    trust.grant(scan(shop))
    assert cli(shop, "run", "--headless", "napraw rabat").exit_code == 2
    with store.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM runs").fetchone() == (0,)


@pytest.mark.parametrize("text", ["how does the total work", "zrób przegląd koszyka"])
def test_a_front_end_learns_the_mode_and_starts_an_answer(
    repo: Path, fake: Fake, client: Client, text: str
) -> None:
    fake.steps({"message": "Yes."})
    routed = client.call("route", request=text)
    compiled = client.call("compile", repo=str(repo), request=text)
    assert routed["mode"] == compiled["spec"]["mode"]
    assert routed["mode"] in {"ask", "review"}

    run_id = client.call("runs.start", repo=str(repo), compile_id=compiled["compile_id"])["run_id"]
    client.wait(lambda: any(e["run"]["status"] != "running" for e in client.events()))
    done = client.events()[-1]["run"]

    assert done["status"] == "answered"
    assert done["branch"] == ""
    assert done["spend"]["processed"] == 110
    assert client.call("runs.open") == []
    assert run_id == done["id"]


def test_an_answer_says_which_of_the_files_it_names_are_there(
    repo: Path, fake: Fake, client: Client
) -> None:
    said = f"See `src/shop/cart.py:3`, [the rules]({repo}/AGENTS.md), gone.py, and os.path."
    fake.steps({"message": said})
    compiled = client.call("compile", repo=str(repo), request="Where is the total computed?")
    client.call("runs.start", repo=str(repo), compile_id=compiled["compile_id"])
    client.wait(lambda: any(e["run"]["status"] != "running" for e in client.events()))
    done = client.events()[-1]["run"]
    assert done["named"] == ["src/shop/cart.py", "AGENTS.md"]
    assert done["since"] <= time.time()


def test_a_codex_follow_up_counts_its_own_tokens_not_the_session_again(
    repo: Path, fake: Fake
) -> None:
    fake.steps({"tokens": 5000}, {"tokens": 700}, {"tokens": 60})
    cli(repo, "ask", "is the cart ok?", "-a", "codex")
    cli(repo, "runs", "reply", "1", "why")
    cli(repo, "runs", "reply", "1", "and now")

    found = usage.task_calls(1, None)

    assert [c.input_tokens for c in found] == [5000, 700, 60]
