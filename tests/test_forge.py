"""Pull requests through the Core protocol, against a fake `gh`."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from jamnik import forge, usage
from jamnik.usage import UsageFilter
from tests.agent_fakes import FIXED, Fake, cart, worktree_of
from tests.gh_fake import FakeGh, check, pull
from tests.protocol_client import Client


def git(cwd: Path, *args: str) -> str:
    assert cwd, "git would run in the directory the tests started in"
    out = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return out.stdout.strip()


@pytest.fixture
def gh(fake: Fake) -> FakeGh:
    return FakeGh(fake.log.parent)


@pytest.fixture
def hub(repo: Path, tmp_path: Path) -> Path:
    """A repository that was pushed once and whose remote now has a GitHub address."""
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(repo, "branch", "-M", "main")
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", "-u", "origin", "main")
    git(repo, "remote", "set-url", "origin", "https://github.com/acme/shop.git")
    git(repo, "switch", "-qc", "topic")
    return repo


class Pulls:
    def __init__(self, client: Client, repo: Path) -> None:
        self.client, self.repo = client, str(repo)

    def __call__(self, method: str, **params: Any) -> Any:
        return self.client.call(f"pulls.{method}", repo=self.repo, **params)

    def refused(self, method: str, **params: Any) -> str:
        error = self.client.reply(f"pulls.{method}", repo=self.repo, **params)["error"]
        assert error["code"] == -32001
        return error["message"]


@pytest.fixture
def pulls(client: Client, hub: Path, gh: FakeGh) -> Pulls:
    return Pulls(client, hub)


@pytest.mark.parametrize(
    ("url", "name", "slug"),
    [
        ("git@github.com:acme/shop.git", "GitHub", "acme/shop"),
        ("ssh://git@ssh.github.com:443/acme/shop.git", "GitHub", "acme/shop"),
        ("https://user:token@github.com/acme/shop", "GitHub", "acme/shop"),
        ("https://gitlab.com/acme/shop.git", "GitLab", None),
        ("/srv/git/shop.git", None, None),
    ],
)
def test_the_service_comes_from_the_remote(
    pulls: Pulls, hub: Path, url: str, name: str | None, slug: str | None
) -> None:
    git(hub, "remote", "set-url", "origin", url)
    state = pulls("state")
    assert (state["name"], state["repo"], state["ready"]) == (name, slug, slug is not None)
    assert "token" not in json.dumps(state)


def test_a_signed_out_cli_says_how_to_sign_in(pulls: Pulls, gh: FakeGh) -> None:
    gh.save(signed_in=False)
    assert pulls("state")["fix"] == "gh auth login --hostname github.com"


def test_a_pull_request_shows_ci_reviews_and_what_blocks_it(pulls: Pulls) -> None:
    assert [(p["number"], p["passed"], p["failed"]) for p in pulls("list")] == [(7, 1, 1)]

    shown = pulls("show", number=7)

    assert not shown["ready"]
    assert [i["text"] for i in shown["readiness"] if i["state"] == "blocked"] == [
        "CI failed: ci / lint.",
        "A reviewer asked for changes.",
    ]
    assert shown["threads"][0]["comments"][0]["body"] == "What about a negative percent?"
    assert shown["evidence"] is None


@pytest.mark.parametrize(
    ("over", "ready", "says"),
    [
        ({}, True, "Approved."),
        ({"isDraft": True}, False, "It is a draft."),
        ({"mergeable": "CONFLICTING"}, False, "It conflicts with main."),
        ({"mergeable": "UNKNOWN"}, False, "GitHub has not said yet whether it conflicts."),
        ({"statusCheckRollup": [check("e2e", None)]}, False, "CI is running: ci / e2e."),
        ({"mergeStateStatus": "BLOCKED"}, False, "The repository's branch rules block the merge."),
        ({"mergeStateStatus": "BEHIND"}, False, "The branch is behind main and must be updated."),
    ],
)
def test_merge_readiness(
    pulls: Pulls, gh: FakeGh, over: dict[str, Any], ready: bool, says: str
) -> None:
    good = {
        "reviewDecision": "APPROVED",
        "statusCheckRollup": [check("test", "SUCCESS")],
        "mergeStateStatus": "CLEAN",
    }
    gh.save(pulls=[pull(**(good | over))], threads=[])
    shown = pulls("show", number=7)
    assert shown["ready"] is ready
    assert says in [i["text"] for i in shown["readiness"]]


def test_the_diff_leaves_out_files_with_secrets(pulls: Pulls) -> None:
    text = pulls("diff", number=7)["text"]
    assert "min(percent, 100)" in text
    assert "hunter2" not in text


def take_a_run(client: Client, repo: Path, fake: Fake) -> int:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    compiled = client.call("compile", repo=str(repo), request="Fix the discount rounding in cart")
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    client.wait(
        lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["status"] != "running"
    )
    client.call("runs.take", repo=str(repo), run_id=run_id)
    return run_id


def test_a_draft_carries_the_evidence_and_only_the_confirmed_text_is_published(
    pulls: Pulls, client: Client, hub: Path, fake: Fake, gh: FakeGh
) -> None:
    run_id = take_a_run(client, hub, fake)
    git(hub, "commit", "-qam", "Fix the discount rounding")
    assert pulls("propose")["blocked"] == "Push the branch first."
    git(hub, "update-ref", "refs/remotes/origin/topic", "HEAD")

    draft = pulls("propose")

    assert draft["blocked"] is None
    assert (draft["title"], draft["base"], draft["head"]) == (
        "Fix the discount rounding",
        "main",
        "topic",
    )
    assert draft["evidence"]["run_id"] == run_id
    assert draft["evidence"]["exact"]
    assert "on exactly this code" in draft["body"]
    assert "`make test` passes." in draft["body"]
    assert str(hub) not in draft["body"]
    assert gh.published == []

    mine = {"title": "--title of mine", "body": "Edited.", "base": "main", "head": "topic"}
    number = pulls("create", pull=mine)["number"]

    assert number == 8
    [sent] = gh.published
    assert sent["stdin"] == "Edited."
    assert "--title=--title of mine" in sent["argv"]
    assert pulls("show", number=8)["title"] == "--title of mine"


def test_evidence_says_when_the_branch_holds_more_than_was_verified(
    pulls: Pulls, client: Client, hub: Path, fake: Fake
) -> None:
    take_a_run(client, hub, fake)
    (hub / "extra.txt").write_text("not verified\n")
    git(hub, "add", "-A")
    git(hub, "commit", "-qm", "More")

    draft = pulls("propose")

    assert not draft["evidence"]["exact"]
    assert "the branch has other changes too" in draft["body"]


def test_nothing_to_propose_from_the_base_branch(pulls: Pulls, hub: Path) -> None:
    git(hub, "switch", "-q", "main")
    assert "Create a branch" in pulls("propose")["blocked"]


def test_comments_and_replies_send_exactly_the_text(pulls: Pulls, gh: FakeGh) -> None:
    pulls("comment", number=7, body="Good point.\n@$(x)")
    pulls("comment", number=7, body="Fixed.", reply_to=991)

    first, second = gh.published
    assert first["stdin"] == "Good point.\n@$(x)"
    assert "repos/acme/shop/pulls/7/comments/991/replies" in second["argv"]
    assert json.loads(second["stdin"]) == {"body": "Fixed."}


def test_a_review_is_one_counted_call_and_publishes_nothing(
    pulls: Pulls, fake: Fake, gh: FakeGh
) -> None:
    finding = {"file": "src/shop/cart.py", "problem": "A negative percent raises the total."}
    fake.steps({"output": {"approve": False, "findings": [finding]}})

    found = pulls("review", number=7, reviewer={"provider": "codex", "model": "m-1"})

    assert found["findings"][0]["problem"] == finding["problem"]
    assert len(fake.calls) == 1
    sent = json.dumps(fake.calls[0])
    assert "Discounts above 100%" in sent
    assert "min(percent, 100)" in sent
    assert "hunter2" not in sent
    [counted] = usage.calls(UsageFilter())
    assert (counted.role, counted.model) == ("review", "m-1")
    assert gh.published == []


def test_a_review_waits_for_the_running_agent(
    pulls: Pulls, client: Client, hub: Path, fake: Fake
) -> None:
    fake.steps({"sleep": 30})
    compiled = client.call("compile", repo=str(hub), request="napraw rabat")
    run_id = client.call(
        "runs.start", repo=str(hub), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    assert "still working" in pulls.refused("review", number=7)
    client.wait(fake.log.exists)
    client.call("runs.cancel", repo=str(hub), run_id=run_id)


def test_an_error_from_gh_is_shown_without_a_token(pulls: Pulls, gh: FakeGh) -> None:
    gh.save(fail="HTTP 401: Bad credentials ghp_" + "a" * 36)
    said = pulls.refused("list")
    assert "HTTP 401" in said
    assert "aaaa" not in said


def test_the_visible_diff_keeps_everything_else() -> None:
    assert forge.visible("diff --git a/x b/x\n+1\n") == "diff --git a/x b/x\n+1\n"
