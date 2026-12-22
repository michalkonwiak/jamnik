"""Which code a run works on: nothing local is ignored without a word, and nothing of the user's
is touched."""

import subprocess
from pathlib import Path

import pytest

from jamnik import loop, tree
from jamnik.repo import scan
from jamnik.tree import TreeKind
from tests.agent_fakes import BROKEN, FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client
from tests.test_modes import cli, last_run


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def state_of(repo: Path) -> tuple[str, ...]:
    """What a run must leave alone: status, index, HEAD, branches, stash."""
    asked = (
        ("status", "--porcelain", "--untracked-files=all"),
        ("diff", "--cached"),
        ("diff",),
        ("rev-parse", "HEAD"),
        ("stash", "list"),
    )
    return tuple(git(repo, *a) for a in asked)


def test_a_change_starts_from_the_uncommitted_work_and_comes_back_on_top_of_it(
    repo: Path, fake: Fake
) -> None:
    (repo / "src/shop/notes.py").write_text("NEW = 1\n")
    (repo / "src/shop/auth.py").write_text("# mine\n" + (repo / "src/shop/auth.py").read_text())
    git(repo, "add", "src/shop/auth.py")
    before = state_of(repo)
    wt = Path(worktree_of(repo))
    fake.steps({"write": {cart(str(wt)): FIXED}})

    result = cli(repo, "run", "--headless", "napraw rabat w apply_discount", "-a", "codex")

    run = last_run(repo)
    assert run.tree
    assert run.tree.kind is TreeKind.SNAPSHOT
    assert run.tree.changed == ["src/shop/auth.py", "src/shop/notes.py"]
    assert "with your 2 uncommitted files" in result.output
    assert (wt / "src/shop/notes.py").read_text() == "NEW = 1\n"
    assert (wt / "src/shop/auth.py").read_text().startswith("# mine")
    assert run.bundle
    assert list(run.bundle.changed_files) == ["src/shop/cart.py"], "only the agent's own change"
    assert state_of(repo) == before

    taken = cli(repo, "runs", "take", "1")
    assert taken.exit_code == 0, taken.output
    assert (repo / "src/shop/cart.py").read_text() == FIXED
    assert (repo / "src/shop/notes.py").read_text() == "NEW = 1\n"
    assert git(repo, "branch", "--list", "jamnik/*") == ""


def test_secrets_and_large_new_files_stay_out_and_are_named(repo: Path, fake: Fake) -> None:
    (repo / "prod.pem").write_text("KEY")
    (repo / "dump.sql").write_bytes(b"x" * (tree.UNTRACKED_LIMIT + 1))
    (repo / "ok.py").write_text("A = 1\n")
    wt = Path(worktree_of(repo))
    fake.steps({"write": {cart(str(wt)): FIXED}})

    result = cli(repo, "run", "--headless", "napraw rabat", "-a", "codex")

    run = last_run(repo)
    assert run.tree
    assert run.tree.left_out == ["dump.sql", "prod.pem"]
    assert "not in it: dump.sql, prod.pem" in result.output
    assert (wt / "ok.py").exists()
    assert not (wt / "prod.pem").exists()


def test_a_renamed_and_a_deleted_file_are_copied_as_such(repo: Path) -> None:
    git(repo, "mv", "src/shop/orders.py", "src/shop/totals.py")
    (repo / "src/shop/auth.py").unlink()
    here = scan(repo)

    copy = tree.held_by(here, tree.preview(here, None, edits=True))

    names = git(repo, "ls-tree", "-r", "--name-only", copy).splitlines()
    assert "src/shop/totals.py" in names
    assert not {"src/shop/orders.py", "src/shop/auth.py"} & set(names)


def test_another_commit_is_read_in_a_copy_that_goes_away_with_the_run(
    repo: Path, fake: Fake
) -> None:
    old = git(repo, "rev-parse", "HEAD")
    (repo / "src/shop/cart.py").write_text(BROKEN + "# later\n")
    before = state_of(repo)
    fake.steps({"message": "Yes."})

    result = cli(repo, "ask", "is the cart total right?", "--at", "HEAD", "-a", "codex")

    assert result.exit_code == 0, result.output
    run = last_run(repo)
    assert run.tree
    assert (run.tree.kind, run.tree.commit, run.tree.ref) == (TreeKind.COMMIT, old, "HEAD")
    assert Path(fake.calls[0]["cwd"]).resolve() == Path(run.worktree).resolve() != repo.resolve()
    assert "# later" not in (Path(run.worktree) / "src/shop/cart.py").read_text()
    assert state_of(repo) == before
    cli(repo, "runs", "drop", "1")
    assert not Path(run.worktree).exists()
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_a_branch_that_does_not_exist_or_reads_as_an_option_is_refused(
    repo: Path, fake: Fake
) -> None:
    for ref in ("nope", "--all"):
        result = cli(repo, "ask", "is the cart total right?", f"--at={ref}", "-a", "codex")
        assert result.exit_code == 2
        assert "no branch or commit" in " ".join(result.output.replace("│", " ").split())
    assert fake.calls == []


def test_a_commit_with_agent_configuration_nobody_trusted_is_not_run(
    repo: Path, fake: Fake
) -> None:
    git(repo, "switch", "-q", "-c", "odd")
    (repo / ".claude").mkdir()
    (repo / ".claude/settings.json").write_text("{}")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "Add settings")
    git(repo, "switch", "-q", "main") if "main" in git(repo, "branch") else git(
        repo, "switch", "-q", "master"
    )

    cli(repo, "ask", "is the cart total right?", "--at", "odd", "-a", "codex")

    assert fake.calls == []
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_an_existing_worktree_is_a_checkout_like_any_other(repo: Path, fake: Fake) -> None:
    mine = repo.parent / "mine"
    git(repo, "worktree", "add", "-q", "-b", "side", str(mine))
    (mine / "src/shop/auth.py").write_text("# side work\n")
    wt = Path(worktree_of(mine))
    fake.steps({"message": "Yes."}, {"write": {cart(str(wt.with_name("mine-2"))): FIXED}})

    assert cli(mine, "ask", "is the cart total right?", "-a", "codex").exit_code == 0
    assert Path(fake.calls[0]["cwd"]).resolve() == mine.resolve()
    cli(mine, "run", "--headless", "napraw rabat", "-a", "codex")
    run = last_run(mine)
    assert run.tree
    assert run.tree.changed == ["src/shop/auth.py"]
    loop.drop(run)
    assert (mine / "src/shop/auth.py").read_text() == "# side work\n"


@pytest.mark.parametrize(
    ("mode", "ref", "kind"),
    [
        ("ask", None, "live"),
        ("implement", None, "snapshot"),
        ("implement", "HEAD", "commit"),
        ("ask", "HEAD", "commit"),
    ],
)
def test_a_front_end_can_show_the_code_before_a_run(
    repo: Path, client: Client, mode: str, ref: str | None, kind: str
) -> None:
    (repo / "src/shop/cart.py").write_text(BROKEN + "# mine\n")
    shown = client.call("tree.preview", repo=str(repo), mode=mode, ref=ref)
    assert shown["kind"] == kind
    assert shown["changed"] == ([] if ref else ["src/shop/cart.py"])
