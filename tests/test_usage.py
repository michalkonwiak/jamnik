"""What the usage reports say, from calls recorded by runs of fake agents."""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from jamnik import store, usage
from jamnik.backends import Usage
from jamnik.cli import app
from jamnik.usage import Bucket, CallRole, UsageFilter
from tests.agent_fakes import BROKEN, FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client


def claude_model(tokens: int, cost: float) -> dict[str, Any]:
    """`modelUsage` as Claude Code reports it: the whole session so far."""
    return {
        "claude-opus-x": {
            "inputTokens": tokens,
            "cacheReadInputTokens": tokens * 9,
            "cacheCreationInputTokens": 0,
            "outputTokens": 50,
            "costUSD": cost,
        }
    }


def run(client: Client, repo: Path, agent: str) -> dict[str, Any]:
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent=agent
    )["run_id"]

    def show() -> dict[str, Any]:
        return client.call("runs.show", repo=str(repo), run_id=run_id)

    client.wait(lambda: show()["status"] != "running")
    return show()


def test_a_resumed_claude_session_is_not_counted_twice(
    client: Client, repo: Path, fake: Fake
) -> None:
    path = cart(worktree_of(repo))
    fake.steps(
        {"write": {path: BROKEN + "# a\n"}, "cost": 0.10, "modelUsage": claude_model(100, 0.10)},
        {"write": {path: FIXED}, "cost": 0.25, "modelUsage": claude_model(300, 0.25)},
    )

    shown = run(client, repo, "claude")

    assert shown["rounds"] == 1
    assert shown["cost_usd"] == pytest.approx(0.25)  # not 0.10 + 0.25
    assert shown["tokens"] == 3050
    assert shown["models"] == ["claude-opus-x"]
    calls = client.call("usage.calls", repo=str(repo), run_id=shown["id"])
    assert [(c["role"], c["input_tokens"]) for c in calls] == [("implement", 1000), ("fix", 2000)]
    assert calls[1]["cost_usd"] == pytest.approx(0.15)


def test_codex_reports_its_cached_and_reasoning_tokens_and_a_switched_model(
    client: Client, repo: Path, fake: Fake
) -> None:
    fake.steps(
        {
            "write": {cart(worktree_of(repo)): FIXED},
            "usage": {"cached_input_tokens": 80, "reasoning_output_tokens": 4},
            "rerouted": "gpt-x -> gpt-y",
        }
    )

    shown = run(client, repo, "codex")

    (call,) = client.call("usage.calls", repo=str(repo), run_id=shown["id"])
    assert (call["cached_input_tokens"], call["reasoning_tokens"]) == (80, 4)
    assert call["cost_usd"] is None
    assert call["reported"] == ["gpt-y"]
    report = client.call("usage.report")
    assert report["totals"]["cost_usd"] is None  # unknown, not zero
    assert report["totals"]["calls_without_cost"] == 1
    assert report["by_model"][0] | {"totals": None} == {
        "provider": "codex",
        "model": "gpt-y",
        "confirmed": True,
        "totals": None,
    }
    assert report["workflows"][0]["first_pass"] == 1


def record(at: float, role: str, tokens: int, repo: str = "/r/shop", **kw: Any) -> None:
    store.record_call(
        Path(repo),
        role,
        kw.pop("provider", "codex"),
        kw.pop("model", "gpt-x"),
        None,
        Usage(seconds=1, input_tokens=tokens, output_tokens=0, cost_usd=kw.pop("cost", None)),
        **kw,
    )
    with store.connect() as conn:
        conn.execute("UPDATE calls SET at = ? WHERE id = (SELECT MAX(id) FROM calls)", (at,))


DAY = 86400


def test_periods_have_no_holes_and_compare_with_the_period_before() -> None:
    now = time.time()
    record(now - 20 * DAY, "implement", 0)
    record(now - 9 * DAY, "implement", 100)
    record(now - 5 * DAY, "implement", 300)
    record(now, "compile", 50)

    report = usage.report(UsageFilter(since=now - 7 * DAY))

    assert report.totals.tokens == 350
    assert report.previous
    assert report.previous.tokens == 100
    assert len(report.periods) == 8
    assert [p.totals.tokens for p in report.periods if p.totals.calls] == [300, 50]
    assert report.periods[-1].own_tokens == 50
    months = usage.report(UsageFilter(), Bucket.MONTH).periods
    assert sum(p.totals.tokens for p in months) == 450


def test_a_period_before_recording_began_is_not_compared_or_drawn_as_zero() -> None:
    now = time.time()
    record(now - 9 * DAY, "implement", 100)
    record(now, "implement", 700)

    assert usage.report(UsageFilter(since=now - 7 * DAY)).previous is None
    assert len(usage.report(UsageFilter(since=now - 30 * DAY)).periods) == 10


def test_filters_narrow_by_project_model_and_role() -> None:
    now = time.time()
    record(now, "implement", 100, repo="/r/a")
    record(now, "review", 20, repo="/r/a", provider="claude", model="opus", cost=0.5)
    record(now, "implement", 7, repo="/r/b")

    def tokens(**f: Any) -> int:
        return usage.report(UsageFilter(**f)).totals.tokens

    assert tokens(repo="/r/a") == 120
    assert tokens(model="opus") == 20
    assert tokens(role=CallRole.IMPLEMENT) == 107
    own = [r for r in usage.report(UsageFilter()).by_role if r.own]
    assert [(r.role, r.totals.tokens) for r in own] == [(CallRole.REVIEW, 20)]


def test_an_accepted_change_carries_the_cost_of_the_dropped_ones() -> None:
    now = time.time()
    for closed, cost in (("taken", 1.0), ("dropped", 3.0)):
        run_id = store.new_run(Path("/r/shop"))
        store.save_run(run_id, "verified", json.dumps({"closed": closed, "rounds": 0}))
        record(now, "implement", 100, run_id=run_id, cost=cost)

    delivery = usage.report(UsageFilter()).delivery

    assert (delivery.taken, delivery.dropped) == (1, 1)
    assert delivery.tokens_per_taken == 200
    assert delivery.cost_per_taken == 4.0


def test_a_partly_unknown_cost_gives_no_cost_per_change() -> None:
    run_id = store.new_run(Path("/r/shop"))
    store.save_run(run_id, "verified", json.dumps({"closed": "taken", "rounds": 0}))
    record(time.time(), "implement", 100, run_id=run_id, cost=1.0)
    record(time.time(), "fix", 100, run_id=run_id)

    assert usage.report(UsageFilter()).delivery.cost_per_taken is None


def test_the_export_lists_calls_and_goes_only_to_a_data_file(
    client: Client, tmp_path: Path
) -> None:
    record(time.time(), "implement", 100)
    target = tmp_path / "usage.csv"

    client.call("usage.export", path=str(target))

    header, row = target.read_text().splitlines()
    assert header.startswith("id,at,repo")
    assert "implement,codex,gpt-x" in row
    refused = client.reply("usage.export", path=str(tmp_path / ".zshrc"))
    assert refused["error"]["code"] == -32602


def test_the_cli_reports_and_exports_this_repositorys_calls(
    client: Client, repo: Path, fake: Fake, tmp_path: Path
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    run(client, repo, "codex")
    out = tmp_path / "calls.json"

    shown = CliRunner().invoke(app, ["usage", "-C", str(repo), "--export", str(out)])

    assert shown.exit_code == 0, shown.output
    assert "1 call," in shown.output
    assert "(agent)" in shown.output
    assert "runs 1: verified 1" in shown.output
    assert [c["role"] for c in json.loads(out.read_text())] == ["implement"]
