"""Observations about usage: each from the record, with the runs it rests on, and none without
enough data."""

import json
from pathlib import Path

from jamnik import insights, loop, store
from jamnik.backends import Source, Usage
from jamnik.insights import Insight, InsightKind
from jamnik.repo import scan
from jamnik.usage import UsageFilter
from tests.agent_fakes import BROKEN, Fake, cart, worktree_of
from tests.protocol_client import Client
from tests.test_modes import cli

BIG = "x" * 40_000


def ran(
    repo: Path,
    tokens: int,
    status: str = "answered",
    actions: tuple[Source, ...] = (),
    cached: int | None = None,
    turns: int = 1,
    note: str | None = None,
) -> int:
    root = scan(repo).root
    run_id = store.new_run(root)
    state = {
        "tokens": tokens * turns,
        "mode": "ask",
        "agent": "codex",
        "note": note,
        "actions": [a.model_dump() for a in actions],
    }
    store.save_run(run_id, status, json.dumps(state))
    for n in range(turns):
        usage = Usage(input_tokens=tokens, output_tokens=0, seconds=1.0, cached_input_tokens=cached)
        role = "answer" if n == 0 or note is None else "fix"
        store.record_call(root, role, "codex", None, None, usage, run_id=run_id)
    return run_id


def seen(kind: InsightKind) -> list[Insight]:
    return [i for i in insights.find(UsageFilter()).found if i.kind is kind]


def test_a_run_far_above_its_kind_stands_out_once_there_are_enough(repo: Path) -> None:
    ordinary = [ran(repo, 100_000) for _ in range(3)]
    odd = ran(repo, 900_000)
    assert seen(InsightKind.COSTLY) == [], "four runs have no usual"

    ran(repo, 110_000)

    (costly,) = seen(InsightKind.COSTLY)
    assert [r.id for r in costly.runs] == [odd]
    assert odd not in ordinary
    assert "900k" in costly.text
    assert costly.rests_on == "The median of 5 runs of the same mode and agent."


def test_content_that_came_back_unchanged_is_named_and_an_edited_file_is_not(repo: Path) -> None:
    same = Source(label="cat big.py", chars=40_000, digest="aaa")
    ran(repo, 1_000, actions=(same, Source(label="ls", chars=10), same, same))
    ran(repo, 1_000, actions=(same, same.model_copy(update={"digest": "bbb"})))

    (again,) = seen(InsightKind.REPEATED)

    assert "cat big.py, 3 times" in again.text
    assert again.tokens == 20_000
    assert again.estimate
    assert "about" in again.text
    assert [r.id for r in again.runs] == [1]


def test_the_largest_outputs_are_named_with_their_share(repo: Path) -> None:
    ran(
        repo,
        1_000,
        actions=(
            Source(label="cat uv.lock", chars=40_000),
            Source(label="cat a.py", chars=40_000),
            Source(label="ls", chars=400),
        ),
    )
    (source,) = seen(InsightKind.SOURCE)
    assert "cat uv.lock, about 10k" in source.text
    assert "99%" in source.text


def test_a_later_turn_that_missed_the_cache_is_told_from_one_that_did_not(repo: Path) -> None:
    ran(repo, 200_000, cached=190_000, turns=2)
    (fine,) = seen(InsightKind.CACHE)
    assert "95%" in fine.text
    assert fine.try_this is None

    cold = ran(repo, 200_000, cached=10_000, turns=2)
    (missed,) = seen(InsightKind.CACHE)
    assert "In 1 run a later turn read most of its conversation anew: 190k" in missed.text
    assert [r.id for r in missed.runs] == [cold]


def test_a_cache_the_cli_does_not_report_is_not_called_empty(repo: Path) -> None:
    ran(repo, 900_000)
    assert seen(InsightKind.CACHE) == []


def test_a_fix_turn_that_got_nowhere_counts_only_that_turn(repo: Path, fake: Fake) -> None:
    path = cart(worktree_of(repo))
    fake.steps({"write": {path: BROKEN + "# a\n"}, "tokens": 5_000}, {"tokens": 90})
    cli(repo, "run", "--headless", "napraw rabat", "-a", "codex")
    (stalled,) = seen(InsightKind.STALLED)
    assert stalled.text.startswith("1 fix turn changed nothing the checks could see")
    assert stalled.tokens == 90
    assert loop.STALLED[0] == store.run_details({1})[0].note


def test_runs_without_a_result_are_added_up(repo: Path) -> None:
    ran(repo, 80_000, status="failed")
    ran(repo, 70_000, status="over_budget")
    ran(repo, 900_000)
    (lost,) = seen(InsightKind.NO_RESULT)
    assert lost.text == (
        "150k tokens went into runs without a result: 1 failed and 1 stopped at a limit."
    )


def test_what_jamnik_used_itself_is_stated_even_when_it_is_nothing(repo: Path) -> None:
    ran(repo, 9_000)
    (own,) = seen(InsightKind.OVERHEAD)
    assert own.text == "JAMNIK made no model call of its own."
    usage = Usage(input_tokens=1_000, output_tokens=0, seconds=1.0)
    store.record_call(scan(repo).root, "review", "codex", None, None, usage, run_id=1)
    (own,) = seen(InsightKind.OVERHEAD)
    assert "10.0% of all: 1 review." in own.text


def test_nothing_is_observed_about_a_period_without_calls(client: Client, repo: Path) -> None:
    ran(repo, 1_000)
    empty = client.call("usage.insights", filter={"until": 1.0})
    assert empty == {"found": [], "runs": 0, "itemised": 0}


def test_the_cli_says_what_stands_out_and_how_much_it_could_see(repo: Path) -> None:
    ran(repo, 1_000, actions=(Source(label="cat big.py", chars=len(BIG)),))
    ran(repo, 1_000)
    said = cli(repo, "usage").output
    assert "cat big.py, about 10k" in said
    assert "1 of 2 runs have no list of what the agent read." in said
