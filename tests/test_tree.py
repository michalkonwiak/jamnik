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


def commit(repo: Path, message: str = "More") -> None:
    git(repo, "add", "-A", "-f")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message)


def test_a_change_to_any_kind_of_file_comes_back_byte_for_byte(repo: Path, fake: Fake) -> None:
    """Windows line ends, a file that is not UTF-8, a binary, trailing blanks, an odd name."""
    kinds = {
        "crlf.txt": (b"one\r\ntwo\r\nthree\r\n", b"one\r\n2\r\nthree\r\n"),
        "latin2.txt": ("zażółć\njaźń\n".encode("iso-8859-2"), "żółw\njaźń\n".encode("iso-8859-2")),
        "logo.bin": (bytes(range(256)), bytes(reversed(range(256)))),
        "blank.txt": (b"a\nb\n \n", b"A\nb\n \n"),
        "src/żółw [1].py": (b"A = 1\n", b"A = 2\n"),
        "build/make.py": (b"A = 1\n", b"A = 2\n"),
        "mode.sh": (b"true\n", b"true\n# \n"),
    }
    for name, (before, _) in kinds.items():
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_bytes(before)
    commit(repo)
    wt = Path(worktree_of(repo))
    fake.steps(
        {
            "write": {cart(str(wt)): FIXED},
            "bytes": {str(wt / n): list(a) for n, (_, a) in kinds.items()},
        }
    )

    result = cli(repo, "run", "--headless", "napraw rabat w apply_discount", "-a", "codex")
    assert result.exit_code == 0, result.output
    shown, _ = loop.peek(last_run(repo))
    taken = cli(repo, "runs", "take", "1")

    assert taken.exit_code == 0, taken.output
    for name, (_, after) in kinds.items():
        assert (repo / name).read_bytes() == after, name
        assert name in shown, name


def test_what_the_agent_made_and_the_change_does_not_hold_is_named(repo: Path, fake: Fake) -> None:
    (repo / "src/shop/credentials.py").write_text("A = 1\n")
    commit(repo)
    wt = Path(worktree_of(repo))
    fake.steps(
        {
            "write": {
                cart(str(wt)): FIXED,
                str(wt / "src/shop/credentials.py"): "A = 2\n",
                str(wt / "local.pem"): "KEY",
                str(wt / "build/out.js"): "x",
            }
        }
    )
    cli(repo, "run", "--headless", "napraw rabat w apply_discount", "-a", "codex")
    run = last_run(repo)
    assert run.note
    assert "build/out.js, local.pem" in run.note
    assert "credentials.py" not in loop.peek(run)[0], "a name like a secret's: never shown"

    cli(repo, "runs", "take", "1")
    assert (repo / "src/shop/credentials.py").read_text() == "A = 2\n", "tracked source is taken"
    assert not (repo / "local.pem").exists()


def test_a_file_edited_during_the_run_is_never_overwritten(repo: Path, fake: Fake) -> None:
    wt = Path(worktree_of(repo))
    fake.steps({"write": {cart(str(wt)): FIXED}})
    cli(repo, "run", "--headless", "napraw rabat w apply_discount", "-a", "codex")
    mine = "# written while the agent worked\n"
    (repo / "src/shop/cart.py").write_text(mine)

    taken = cli(repo, "runs", "take", "1")

    assert taken.exit_code != 0
    assert "does not apply" in taken.output
    assert (repo / "src/shop/cart.py").read_text() == mine
    assert (wt / "src/shop/cart.py").read_text() == FIXED, "the run is still there to try again"


def test_staged_and_unstaged_edits_of_one_file_are_both_in_the_copy(repo: Path) -> None:
    (repo / "Makefile").write_text("test:\n\ttrue\n")
    git(repo, "add", "Makefile")
    (repo / "Makefile").write_text("test:\n\ttrue\nlast:\n\ttrue\n")
    before = state_of(repo)
    here = scan(repo)

    copy = tree.held_by(here, tree.preview(here, None, edits=True))

    assert git(repo, "show", f"{copy}:Makefile") == "test:\n\ttrue\nlast:\n\ttrue"
    assert state_of(repo) == before


def test_links_and_the_executable_bit_are_copied(repo: Path) -> None:
    (repo / "run.sh").write_text("true\n")
    (repo / "run.sh").chmod(0o755)
    (repo / "link").symlink_to("run.sh")
    here = scan(repo)

    copy = tree.held_by(here, tree.preview(here, None, edits=True))

    listed = git(repo, "ls-tree", copy, "run.sh", "link").splitlines()
    assert [row.split()[0] for row in listed] == ["120000", "100755"]


def test_a_repository_inside_the_repository_is_named_as_left_out(repo: Path) -> None:
    inner = repo / "inner"
    inner.mkdir()
    git(inner, "init", "-q")
    (inner / "a.py").write_text("A = 1\n")
    git(inner, "add", ".")
    git(inner, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    here = scan(repo)
    assert tree.preview(here, None, edits=True).left_out == ["inner/"]


def test_ignored_files_are_named_and_installed_packages_are_not_listed(repo: Path) -> None:
    (repo / ".gitignore").write_text("node_modules\nlocal.json\n")
    (repo / "local.json").write_text("{}")
    (repo / "node_modules").mkdir()
    (repo / "node_modules/x.js").write_text("")
    assert tree.preview(scan(repo), None, edits=True).ignored == ["local.json"]


def test_a_change_does_not_start_in_the_middle_of_a_conflict(repo: Path, fake: Fake) -> None:
    git(repo, "switch", "-qc", "other")
    (repo / "src/shop/auth.py").write_text("A = 1\n")
    commit(repo)
    git(repo, "switch", "-q", "main")
    (repo / "src/shop/auth.py").write_text("A = 2\n")
    commit(repo)
    subprocess.run(["git", "merge", "other"], cwd=repo, check=False, capture_output=True)
    fake.steps({"message": "should not run"})

    result = cli(repo, "run", "--headless", "napraw rabat", "-a", "codex")

    assert result.exit_code != 0
    assert "src/shop/auth.py" in result.output
    assert "conflict" in result.output
    assert not fake.calls


def test_a_git_that_cannot_answer_stops_the_run_and_is_not_read_as_no_changes(
    repo: Path, fake: Fake
) -> None:
    (repo / "mine.py").write_text("A = 1\n")
    (repo / ".git/index").write_bytes(b"broken")
    result = cli(repo, "run", "--headless", "napraw rabat", "-a", "codex")
    assert result.exit_code != 0
    assert not fake.calls


def test_a_copy_gets_the_installed_packages_and_cannot_change_yours(repo: Path) -> None:
    (repo / ".gitignore").write_text("node_modules\n")
    (repo / "web").mkdir()
    (repo / "web/package.json").write_text("{}")
    (repo / "package-lock.json").write_text("1")
    commit(repo)
    mine = repo / "web/node_modules/left/index.js"
    mine.parent.mkdir(parents=True)
    mine.write_text("1\n")
    copy = repo.parent / "copy"
    git(repo, "worktree", "add", "-q", "--detach", str(copy))

    brought = tree.copy_packages(repo, copy)

    if not brought:
        pytest.skip("this file system cannot copy without taking space")
    assert brought == ["web/node_modules"]
    (copy / "web/node_modules/left/index.js").write_text("2\n")
    assert mine.read_text() == "1\n"


def test_packages_of_another_lockfile_are_not_copied(repo: Path) -> None:
    (repo / "package.json").write_text("{}")
    (repo / "package-lock.json").write_text("1")
    commit(repo)
    copy = repo.parent / "copy"
    git(repo, "worktree", "add", "-q", "--detach", str(copy))
    (repo / "node_modules").mkdir()
    (repo / "package-lock.json").write_text("2")
    assert tree.copy_packages(repo, copy) == []
