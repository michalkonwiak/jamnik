"""The user's checkout through the Core protocol: staging, commits, branches, and a remote that is
another directory on disk."""

import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.agent_fakes import FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client


def git(cwd: Path, *args: str) -> str:
    assert cwd, "git would run in the directory the tests started in"
    out = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return out.stdout.strip()


@pytest.fixture
def mine(repo: Path) -> Path:
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "Tester")
    (repo / "notes.txt").write_text("".join(f"line {n}\n" for n in range(1, 31)))
    git(repo, "add", "notes.txt")
    git(repo, "commit", "-qm", "Add notes")
    return repo


@pytest.fixture
def remote(mine: Path, tmp_path: Path) -> Path:
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(mine, "remote", "add", "origin", str(bare))
    branch = git(mine, "branch", "--show-current")
    git(mine, "push", "-q", "-u", "origin", branch)
    return bare


class Git:
    def __init__(self, client: Client, repo: Path) -> None:
        self.client, self.repo = client, str(repo)

    def __call__(self, method: str, **params: Any) -> Any:
        return self.client.call(f"git.{method}", repo=self.repo, **params)

    def refused(self, method: str, **params: Any) -> str:
        error = self.client.reply(f"git.{method}", repo=self.repo, **params)["error"]
        assert error["code"] == -32001
        return error["message"]

    def file(self, path: str) -> dict[str, Any]:
        return next(f for f in self("status")["files"] if f["path"] == path)


@pytest.fixture
def do(client: Client, mine: Path) -> Git:
    return Git(client, mine)


def edit(path: Path, *lines: int) -> None:
    text = path.read_text().splitlines()
    for n in lines:
        text[n - 1] += " changed"
    path.write_text("\n".join(text) + "\n")


def test_one_hunk_can_be_staged_committed_and_the_other_kept(do: Git, mine: Path) -> None:
    edit(mine / "notes.txt", 2, 28)
    diff = do("diff", path="notes.txt", staged=False)
    assert diff["hunks"] == 2

    status = do("stage_hunks", path="notes.txt", hunks=[1], digest=diff["digest"], staged=False)

    file = do.file("notes.txt")
    assert (file["staged"], file["unstaged"]) == ("modified", "modified")
    commit = do("commit", message="Change line 28", staged=status["staged"], hooks=False)
    assert commit["subject"] == "Change line 28"
    committed = git(mine, "show", "HEAD:notes.txt")
    assert "line 28 changed" in committed
    assert "line 2 changed" not in committed
    assert "line 2 changed" in (mine / "notes.txt").read_text()


def test_a_staged_hunk_can_be_taken_out_again(do: Git, mine: Path) -> None:
    edit(mine / "notes.txt", 2, 28)
    do("stage", paths=["notes.txt"])
    diff = do("diff", path="notes.txt", staged=True)

    do("stage_hunks", path="notes.txt", hunks=[0], digest=diff["digest"], staged=True)

    staged = do("diff", path="notes.txt", staged=True)["text"]
    assert "line 28 changed" in staged
    assert "line 2 changed" not in staged


def test_a_hunk_from_an_outdated_diff_is_refused(do: Git, mine: Path) -> None:
    edit(mine / "notes.txt", 2)
    diff = do("diff", path="notes.txt", staged=False)
    edit(mine / "notes.txt", 3)

    said = do.refused(
        "stage_hunks", path="notes.txt", hunks=[0], digest=diff["digest"], staged=False
    )

    assert "changed since this diff was shown" in said


def test_a_commit_holds_only_what_the_user_saw_staged(do: Git, mine: Path) -> None:
    edit(mine / "notes.txt", 2)
    seen = do("stage", paths=["notes.txt"])["staged"]
    (mine / "extra.txt").write_text("x\n")
    git(mine, "add", "extra.txt")

    said = do.refused("commit", message="Notes", staged=seen, hooks=False)

    assert "not the ones shown" in said
    assert git(mine, "log", "-1", "--format=%s") == "Add notes"


def test_renames_deletions_and_odd_names_stage_and_unstage(do: Git, mine: Path) -> None:
    git(mine, "mv", "notes.txt", "ważne notatki.txt")
    (mine / "Makefile").unlink()
    (mine / ":(top)x").write_text("not a pathspec\n")
    assert do.file("ważne notatki.txt")["old_path"] == "notes.txt"

    status = do("stage", paths=["Makefile", ":(top)x"])

    states = {f["path"]: f["staged"] for f in status["files"]}
    assert states == {"ważne notatki.txt": "renamed", "Makefile": "deleted", ":(top)x": "added"}
    status = do("unstage", paths=[f["path"] for f in status["files"]])
    assert not any(f["staged"] for f in status["files"])


def test_secrets_are_neither_shown_staged_nor_committed(do: Git, mine: Path) -> None:
    (mine / ".env").write_text("TOKEN=hunter2hunter2\n")
    (mine / "config.py").write_text('KEY = "ghp_' + "a" * 36 + '"\n')

    assert do.file(".env")["secret"]
    assert "hunter2" not in do.refused("diff", path=".env", staged=False)
    assert "secrets" in do.refused("stage", paths=[".env"])
    seen = do("stage", paths=["config.py"])["staged"]
    assert "token" in do.refused("commit", message="Add config", staged=seen, hooks=False)


def plant_hook(repo: Path, folder: str, name: str, body: str) -> None:
    hook = repo / folder / name
    hook.parent.mkdir(exist_ok=True, parents=True)
    hook.write_text(f"#!/bin/sh\n{body}\n")
    hook.chmod(0o755)


def test_hooks_run_only_when_asked_and_only_in_a_trusted_repository(
    do: Git, client: Client, mine: Path
) -> None:
    plant_hook(mine, ".git/hooks", "pre-commit", "touch hook-ran; echo no tests >&2; exit 1")
    edit(mine / "notes.txt", 2)
    status = do("stage", paths=["notes.txt"])
    assert status["commit_hooks"] == ["pre-commit"]

    said = do.refused("commit", message="Notes", staged=status["staged"], hooks=True)
    assert "no tests" in said
    assert (mine / "hook-ran").exists()
    (mine / "hook-ran").unlink()

    client.call("trust.revoke", repo=str(mine))
    said = do.refused("commit", message="Notes", staged=status["staged"], hooks=True)
    assert "workspace trust" in said
    assert not (mine / "hook-ran").exists()

    do("commit", message="Notes", staged=status["staged"], hooks=False)
    assert not (mine / "hook-ran").exists()


def test_a_hook_the_agent_changed_does_not_run_until_it_is_committed(do: Git, mine: Path) -> None:
    git(mine, "config", "core.hooksPath", ".husky")
    plant_hook(mine, ".husky", "pre-commit", "touch hook-ran")
    edit(mine / "notes.txt", 2)
    seen = do("stage", paths=["notes.txt"])["staged"]

    said = do.refused("commit", message="Notes", staged=seen, hooks=True)

    assert ".husky/pre-commit belongs to the git hooks" in said
    assert not (mine / "hook-ran").exists()


def test_the_proposed_message_comes_from_the_run_whose_files_are_staged(
    do: Git, client: Client, mine: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(mine)): FIXED}})
    compiled = client.call("compile", repo=str(mine), request="Fix the discount rounding in cart")
    run = client.call(
        "runs.start", repo=str(mine), compile_id=compiled["compile_id"], agent="codex"
    )
    run_id = run["run_id"]
    client.wait(
        lambda: client.call("runs.show", repo=str(mine), run_id=run_id)["status"] != "running"
    )
    files = client.call("runs.take", repo=str(mine), run_id=run_id)["files"]
    do("stage", paths=files)

    proposal = do("propose")

    assert proposal["message"] == "Fix the discount rounding in cart"
    assert proposal["source"] == f"run #{run_id}"


def test_without_a_run_the_message_names_the_files_in_the_repositorys_style(
    do: Git, mine: Path
) -> None:
    edit(mine / "notes.txt", 2)
    do("stage", paths=["notes.txt"])
    assert do("propose")["message"] == "Update notes.txt"
    git(mine, "commit", "-qm", "docs: change notes")
    for n in range(4):
        git(mine, "commit", "-q", "--allow-empty", "-m", f"chore: step {n}")
    edit(mine / "notes.txt", 3)
    do("stage", paths=["notes.txt"])
    assert do("propose")["message"] == "chore: update notes.txt"


def test_a_branch_carries_uncommitted_work_and_never_loses_it(do: Git, mine: Path) -> None:
    first = do("status")["branch"]
    edit(mine / "notes.txt", 2)

    status = do("switch", branch="topic/one", create=True)

    assert status["branch"] == "topic/one"
    assert status["files"][0]["path"] == "notes.txt"
    git(mine, "commit", "-qam", "Change line 2")
    edit(mine / "notes.txt", 2)
    assert do.refused("switch", branch=first)
    assert "line 2 changed changed" in (mine / "notes.txt").read_text()
    assert "not a valid" in do.refused("switch", branch="--orphan", create=True)
    assert {b["name"] for b in do("branches")} == {first, "topic/one"}


def test_push_publishes_only_the_confirmed_commit(do: Git, mine: Path, remote: Path) -> None:
    do("switch", branch="topic", create=True)
    git(mine, "commit", "-q", "--allow-empty", "-m", "First")
    status = do("status")
    target, head = status["push"], status["head"]
    assert (target["remote"], target["branch"], target["exists"], target["commits"]) == (
        "origin",
        "topic",
        False,
        1,
    )
    git(mine, "commit", "-q", "--allow-empty", "-m", "Second")

    assert "moved" in do.refused("push", target=target, head=head, hooks=False)
    assert "topic" not in git(remote, "branch")

    status = do("status")
    status = do("push", target=status["push"], head=status["head"], hooks=False)
    assert git(remote, "rev-parse", "topic") == status["head"]
    assert status["upstream"] == "origin/topic"
    assert status["push"]["commits"] == 0
    assert all(c["on_remote"] for c in do("log"))


def test_pull_moves_forward_and_leaves_a_diverged_branch_alone(
    do: Git, mine: Path, remote: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(remote), str(other))
    git(other, "config", "user.email", "o@example.invalid")
    git(other, "config", "user.name", "Other")
    git(other, "commit", "-q", "--allow-empty", "-m", "Theirs")
    git(other, "push", "-q")

    assert do("fetch")["behind"] == 1
    assert do("pull")["behind"] == 0
    assert do("log")[0]["subject"] == "Theirs"

    git(other, "commit", "-q", "--allow-empty", "-m", "Theirs again")
    git(other, "push", "-q")
    git(mine, "commit", "-q", "--allow-empty", "-m", "Mine")
    status = do("status")
    said = do.refused("push", target=status["push"], head=status["head"], hooks=False)
    assert "Pull first" in said
    assert "Merge or rebase" in do.refused("pull")
    assert do("log")[0]["subject"] == "Mine"


def test_a_conflict_is_listed_and_staged_only_without_markers(do: Git, mine: Path) -> None:
    first = do("status")["branch"]
    git(mine, "switch", "-qc", "topic")
    (mine / "notes.txt").write_text("theirs\n")
    git(mine, "commit", "-qam", "Theirs")
    git(mine, "switch", "-q", first)
    (mine / "notes.txt").write_text("mine\n")
    git(mine, "commit", "-qam", "Mine")
    subprocess.run(["git", "merge", "topic"], cwd=mine, capture_output=True, check=False)

    status = do("status")
    assert status["operation"] == "merge"
    assert do.file("notes.txt")["conflict"]
    assert "<<<<<<<" in do("diff", path="notes.txt", staged=False)["text"]
    assert "conflict markers" in do.refused("stage", paths=["notes.txt"])

    (mine / "notes.txt").write_text("both\n")
    status = do("stage", paths=["notes.txt"])
    do("commit", message="Merge topic", staged=status["staged"], hooks=False)
    assert do("status")["operation"] is None


def test_history_shows_a_commit_without_its_secrets(do: Git, mine: Path) -> None:
    (mine / ".env").write_text("PASSWORD=hunter2\n")
    edit(mine / "notes.txt", 4)
    git(mine, "add", "-A")
    git(mine, "commit", "-qm", "Both\n\nWhy it changed.")

    head = do("log", limit=1)[0]
    shown = do("show", sha=head["sha"])

    assert head["on_remote"] is None
    assert shown["body"] == "Why it changed."
    assert "line 4 changed" in shown["text"]
    assert "hunter2" not in shown["text"]
    assert do.refused("show", sha="deadbeef") == "no such commit"


def test_a_repository_without_commits_or_git(client: Client, tmp_path: Path) -> None:
    (tmp_path / "plain").mkdir()
    assert "not a git repository" in Git(client, tmp_path / "plain").refused("status")
    git(tmp_path, "init", "-q", "fresh")
    (tmp_path / "fresh" / "a.txt").write_text("a\n")
    do = Git(client, tmp_path / "fresh")
    status = do("stage", paths=["a.txt"])
    assert (status["head"], status["files"][0]["staged"]) == (None, "added")
    assert do("log") == []
    assert do("unstage", paths=["a.txt"])["files"][0]["untracked"]


def test_discarding_leaves_what_is_staged_and_can_be_put_back(do: Git, mine: Path) -> None:
    notes, new = mine / "notes.txt", mine / "sketch.txt"
    edit(notes, 2)
    do("stage", paths=["notes.txt"])
    staged = notes.read_bytes()
    edit(notes, 20)
    both = notes.read_bytes()
    new.write_bytes(b"mine\r\n\x00")
    (mine / "tests/test_cart.py").unlink()

    status = do("discard", paths=["notes.txt", "sketch.txt", "tests/test_cart.py"])
    assert notes.read_bytes() == staged
    assert not new.exists()
    assert (mine / "tests/test_cart.py").exists()
    assert [(f["path"], f["unstaged"]) for f in status["files"]] == [("notes.txt", None)]
    kept = status["discarded"][0]
    assert kept["paths"] == ["notes.txt", "sketch.txt", "tests/test_cart.py"]

    assert do("put_back", id=kept["id"])["discarded"] == []
    assert notes.read_bytes() == both
    assert new.read_bytes() == b"mine\r\n\x00"
    assert not (mine / "tests/test_cart.py").exists()
    assert do.file("notes.txt")["staged"] == "modified"


def test_putting_back_never_overwrites_newer_work(do: Git, mine: Path) -> None:
    notes, new = mine / "notes.txt", mine / "sketch.txt"
    edit(notes, 2)
    new.write_text("first\n")
    first = do("discard", paths=["notes.txt", "sketch.txt"])["discarded"][0]["id"]

    new.write_text("second\n")
    assert "sketch.txt has changes of its own" in do.refused("put_back", id=first)
    new.unlink()
    edit(notes, 5)
    assert "notes.txt has changes of its own" in do.refused("put_back", id=first)
    git(mine, "commit", "-qam", "Newer")
    assert "changed in git since" in do.refused("put_back", id=first)
    assert notes.read_text().splitlines()[4] == "line 5 changed"
    assert "line 2 changed" in git(mine, "show", f"refs/jamnik/discarded/{first}")


def test_what_cannot_be_discarded_is_refused(do: Git, mine: Path) -> None:
    (mine / ".env").write_text("TOKEN=x\n")
    assert "secrets" in do.refused("discard", paths=[".env"])
    edit(mine / "notes.txt", 2)
    do("stage", paths=["notes.txt"])
    assert "no unstaged changes" in do.refused("discard", paths=["notes.txt"])
    inner = mine / "inner"
    inner.mkdir()
    git(inner, "init", "-q")
    (inner / "work.txt").write_text("x\n")
    listed = [f["path"] for f in do("status")["files"] if f["path"].startswith("inner")]
    assert "repository of its own" in do.refused("discard", paths=listed)
    assert (inner / "work.txt").exists()
    assert (mine / ".env").exists()
