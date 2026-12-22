"""The headless loop against fake agent CLIs. No test here starts a real model session."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jamnik import loop, store, trust
from jamnik.agents import ClaudeAgent
from jamnik.cli import app
from jamnik.compiler import compile_task
from jamnik.ir import Risk
from jamnik.repo import scan
from jamnik.trace import trace_path
from jamnik.verify import VerifyLevel
from tests.agent_fakes import BROKEN, FIXED, MAKEFILE, Fake, cart, worktree_of


def run(repo: Path, *args: str):
    return CliRunner().invoke(app, ["run", "--headless", "-a", "codex", "-C", str(repo), *args])


def last_run(repo: Path) -> loop.RunState:
    return loop.RunState.model_validate_json(store.runs(scan(repo).root, 1)[0])


def test_a_refuted_check_goes_back_to_the_same_session_until_it_passes(
    repo: Path, fake: Fake
) -> None:
    wt = worktree_of(repo)
    fake.steps({"write": {cart(wt): BROKEN}}, {"write": {cart(wt): FIXED}})

    result = run(repo, "napraw rabat w apply_discount")

    assert result.exit_code == 0, result.output
    first, second = fake.calls
    assert Path(first["cwd"]).resolve() == Path(wt).resolve()
    assert 'default_permissions="jamnik"' in first["argv"]
    assert any('"."="write"' in a for a in first["argv"])
    assert second["argv"][:2] == ["exec", "resume"]
    assert "th-1" in second["argv"]
    assert "DoD-test" in second["stdin"]
    assert "make test" in second["stdin"]
    state = last_run(repo)
    assert (state.status, state.rounds) == (loop.Status.VERIFIED, 1)
    assert (
        "# fixed"
        in subprocess.run(
            ["git", "show", f"{state.branch}:src/shop/cart.py"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    assert not scan(repo).changed()
    assert "verified" in result.output
    assert f"jamnik runs take {state.id}" in result.output


def test_secrets_and_dependency_folders_never_reach_the_branch(repo: Path, fake: Fake) -> None:
    wt = worktree_of(repo)
    fake.steps({"write": {cart(wt): FIXED, f"{wt}/.env": "TOKEN=x", f"{wt}/node_modules": "junk"}})

    result = run(repo, "napraw rabat")

    assert result.exit_code == 0, result.output
    state = last_run(repo)
    files = subprocess.run(
        ["git", "diff", "--name-only", state.base, state.branch],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert files == ["src/shop/cart.py"]


def test_the_run_stops_refuted_at_the_round_cap(repo: Path, fake: Fake) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): BROKEN}})

    result = run(repo, "napraw rabat", "--max-rounds", "1")

    assert result.exit_code == 1
    assert len(fake.calls) == 2
    state = last_run(repo)
    assert state.status is loop.Status.REFUTED
    assert f"jamnik runs take {state.id}" in result.output  # with the verdict beside it


def test_a_check_that_failed_before_the_run_is_flagged_as_such(repo: Path, fake: Fake) -> None:
    (repo / "Makefile").write_text(MAKEFILE.replace("lint:\n\ttrue", "lint:\n\tfalse"))
    subprocess.run(["git", "commit", "-qam", "Break lint"], cwd=repo, check=True)
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "napraw rabat", "--max-rounds", "1")

    assert result.exit_code == 1
    assert "also failed before your change" in fake.calls[1]["stdin"]
    assert last_run(repo).preexisting == ["DoD-lint"]
    assert "failed before the run too: DoD-lint" in result.output


def test_a_feature_run_spends_no_fix_turn_on_checks_that_were_already_red(
    repo: Path, fake: Fake
) -> None:
    (repo / "Makefile").write_text(MAKEFILE.replace("lint:\n\ttrue", "lint:\n\tfalse"))
    subprocess.run(["git", "commit", "-qam", "Break lint"], cwd=repo, check=True)
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "dodaj kody rabatowe do koszyka")

    assert len(fake.calls) == 1
    state = last_run(repo)
    assert state.status is loop.Status.INCONCLUSIVE
    assert state.rounds == 0
    assert "failed before the run" in (state.note or "")
    assert result.exit_code == 1


def test_the_token_cap_stops_the_run_before_another_turn(repo: Path, fake: Fake) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): BROKEN}, "tokens": 5000})

    result = run(repo, "napraw rabat", "--max-tokens", "1000")

    assert result.exit_code == 1
    assert len(fake.calls) == 1
    state = last_run(repo)
    assert (state.status, state.tokens) == (loop.Status.OVER_BUDGET, 5010)


def test_an_interrupted_run_resumes_from_its_last_checkpoint(repo: Path, fake: Fake) -> None:
    scanned = scan(repo)
    spec = compile_task("napraw rabat", scanned, None).spec
    compile_id = store.record(scanned.root, "offline", None, spec, None)
    state = loop.start(spec, compile_id, scanned, "codex", None, loop.Limits())
    # The agent finished its turn, then the process died before verify ran.
    Path(cart(state.worktree)).write_text(FIXED)
    loop.save(state.model_copy(update={"phase": loop.Phase.VERIFY, "session": "th-1"}))
    fake.steps({"message": "should not run"})

    result = CliRunner().invoke(app, ["run", "-C", str(repo), "--resume", str(state.id)])

    assert result.exit_code == 0, result.output
    assert fake.calls == []
    assert last_run(repo).status is loop.Status.VERIFIED


def test_review_findings_go_to_the_user_not_back_to_the_agent(repo: Path, fake: Fake) -> None:
    # A fix turn on a false alarm degrades correct code; the review flagged 2 of 4 correct
    # changes when measured (ADR 0022).
    wt = worktree_of(repo)
    review = {"approve": False, "findings": [{"file": "src/shop/cart.py", "problem": "no test"}]}
    fake.steps({"write": {cart(wt): FIXED}}, {"output": review})

    result = run(repo, "napraw rabat na produkcji")

    assert result.exit_code == 0, result.output
    execute, reviewer = fake.calls
    assert "stop for approval" not in execute["stdin"]
    assert "No one approves it mid-run" in execute["stdin"]
    assert any('"."="read"' in a for a in reviewer["argv"])
    assert "+# fixed" in reviewer["stdin"]
    output = " ".join(result.output.split())
    assert "Read before taking: 1 possible problem, 1 item not verified." in output
    assert "possible Review-1 no test" in output
    assert "review by codex" in output
    assert "about src/shop/cart.py" in output
    state = last_run(repo)
    assert state.review is not None
    assert not state.review.approve
    assert state.rounds == 0
    assert state.status is loop.Status.VERIFIED


def test_the_reviewer_reads_the_cited_rules_from_your_repository_not_the_worktree(
    repo: Path, fake: Fake
) -> None:
    (repo / "docs").mkdir()
    (repo / "docs/domain.md").write_text(
        "# Shop\n\n## Discounts\n\nA discount is rounded half up to a whole cent.\n"
    )
    loop.git(repo, "add", "-A")
    loop.git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "Rules")
    trust.grant(scan(repo))
    wt = worktree_of(repo)
    fake.steps(
        {"write": {cart(wt): FIXED, f"{wt}/docs/domain.md": "## Discounts\n\nAnything goes.\n"}},
        {"output": {"approve": True, "findings": []}},
    )

    run(repo, "napraw zaokraglanie rabatu na produkcji")

    reviewer = fake.calls[1]["stdin"]
    assert "<rules>" in reviewer
    assert "A discount is rounded half up to a whole cent." in reviewer
    assert "Anything goes" not in reviewer.split("<diff>")[0]


def test_a_high_risk_run_with_no_change_skips_the_review_and_keeps_the_agents_reply(
    repo: Path, fake: Fake
) -> None:
    (repo / "src/shop/cart.py").write_text(FIXED)
    loop.git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "Fix")
    fake.steps({"message": "Plan: migrate keys, then roll back on collision."})

    result = run(repo, "napraw rabat na produkcji")

    assert result.exit_code == 1
    assert len(fake.calls) == 1
    state = last_run(repo)
    assert state.review is None
    assert state.status is loop.Status.NO_CHANGE
    assert "Plan: migrate keys" in result.output


def test_low_risk_work_that_passes_costs_one_agent_turn(repo: Path, fake: Fake) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "napraw rabat")

    assert result.exit_code == 0, result.output
    assert len(fake.calls) == 1
    state = last_run(repo)
    spans = [json.loads(line)["name"] for line in trace_path(state.id).read_text().splitlines()]
    assert spans == ["jamnik.execute", "jamnik.verify", "jamnik.finish"]


def test_a_run_whose_checks_pass_never_runs_them_at_the_base(
    repo: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise AssertionError("the base was checked")

    monkeypatch.setattr(loop, "failing_at", refuse)
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "napraw rabat")

    assert result.exit_code == 0, result.output
    assert last_run(repo).baselined == []


def test_a_missing_git_identity_leaves_the_work_staged_instead_of_crashing(
    repo: Path, fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.delenv(name)
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tuseConfigOnly = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    worktree = worktree_of(repo)
    fake.steps({"write": {cart(worktree): FIXED}})

    result = run(repo, "napraw rabat")

    assert result.exit_code == 0, result.output
    state = last_run(repo)
    assert state.status is loop.Status.VERIFIED
    assert state.commit is None
    assert "not committed" in result.output
    staged = loop.git(worktree, "diff", "--cached", "--name-only")
    assert "src/shop/cart.py" in staged.splitlines()
    assert runs_cli(repo, "take", str(state.id)).exit_code == 0
    assert "# fixed" in (repo / "src/shop/cart.py").read_text()


def test_the_users_git_settings_do_not_change_how_a_diff_reads(
    repo: Path, fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "gitconfig"
    config.write_text(
        "[diff]\n\tmnemonicPrefix = true\n\tnoprefix = true\n[color]\n\tui = always\n"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    run(repo, "napraw rabat")

    diff, _ = loop.peek(last_run(repo))

    assert diff.startswith("diff --git a/src/shop/cart.py b/src/shop/cart.py\n")
    assert "\x1b" not in diff


def test_an_agent_that_changes_nothing_is_not_verified(repo: Path, fake: Fake) -> None:
    fake.steps({"message": "Which rounding mode do you want?"})

    result = run(repo, "zrób żeby było lepiej", "--max-rounds", "0")

    assert result.exit_code == 1
    state = last_run(repo)
    assert state.status is not loop.Status.VERIFIED
    assert state.message == "Which rounding mode do you want?"
    assert "Which rounding mode" in result.output


def test_claude_sessions_may_run_only_the_repository_checks(tmp_path: Path, fake: Fake) -> None:
    fake.steps({"message": "ok"})
    agent = ClaudeAgent()
    trust.grant(scan(tmp_path))

    first = agent.start("task", str(tmp_path), ("make test",))
    again = agent.resume("sess-1", "fix it", str(tmp_path), ("make test",))

    assert (first.session, first.error, first.usage.cost_usd) == ("sess-1", None, 0.01)
    start_argv, resume_argv = (c["argv"] for c in fake.calls)
    assert "Bash(make test:*)" in start_argv
    assert "Bash" not in start_argv
    assert resume_argv[-2:] == ["--resume", "sess-1"]
    assert again.session == "sess-1"
    assert {"--strict-mcp-config", "--disable-slash-commands"} <= set(start_argv)


def test_user_tools_are_loaded_only_when_asked(repo: Path, fake: Fake) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    assert run(repo, "napraw rabat").exit_code == 0
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    assert run(repo, "napraw rabat", "--user-tools").exit_code == 0

    isolated, with_user = (c["argv"] for c in fake.calls)
    assert "--ignore-user-config" in isolated
    assert "--ignore-user-config" not in with_user
    assert last_run(repo).user_tools
    assert "--strict-mcp-config" not in ClaudeAgent(user_tools=True)._cmd(())


def runs_cli(repo: Path, *args: str):
    return CliRunner().invoke(app, ["runs", *args, "-C", str(repo)])


def branches(repo: Path) -> str:
    return loop.git(repo, "branch", "--list", "jamnik/*")


def test_taking_a_run_puts_its_change_in_your_tree_and_cleans_up(repo: Path, fake: Fake) -> None:
    worktree = worktree_of(repo)
    fake.steps({"write": {cart(worktree): FIXED}})
    assert run(repo, "napraw rabat").exit_code == 0
    state = last_run(repo)

    result = runs_cli(repo, "take", str(state.id))

    assert result.exit_code == 0, result.output
    assert "# fixed" in (repo / "src/shop/cart.py").read_text()
    assert "src/shop/cart.py" in scan(repo).changed()
    assert loop.git(repo, "rev-parse", "HEAD") == state.base
    assert not Path(worktree).exists()
    assert not branches(repo)
    assert "taken" in runs_cli(repo).output
    assert runs_cli(repo, "take", str(state.id)).exit_code == 2


def test_a_run_that_conflicts_with_your_edits_is_not_taken(repo: Path, fake: Fake) -> None:
    worktree = worktree_of(repo)
    fake.steps({"write": {cart(worktree): FIXED}})
    assert run(repo, "napraw rabat").exit_code == 0
    mine = "def apply_discount(total_cents: int, percent: int) -> int:\n    return 0\n"
    (repo / "src/shop/cart.py").write_text(mine)

    result = runs_cli(repo, "take", str(last_run(repo).id))

    assert result.exit_code == 1
    assert "src/shop/cart.py" in result.output
    assert (repo / "src/shop/cart.py").read_text() == mine
    assert Path(worktree).exists()
    assert last_run(repo).closed is None


def test_dropping_a_run_removes_its_worktree_and_branch(repo: Path, fake: Fake) -> None:
    worktree = worktree_of(repo)
    fake.steps({"write": {cart(worktree): BROKEN}})
    run(repo, "napraw rabat", "--max-rounds", "0")
    state = last_run(repo)

    result = runs_cli(repo, "drop", str(state.id))

    assert result.exit_code == 0, result.output
    assert not Path(worktree).exists()
    assert not branches(repo)
    assert not scan(repo).changed()
    assert run(repo, "--resume", str(state.id)).exit_code == 2
    assert runs_cli(repo, "drop", str(state.id)).exit_code == 0


def interrupted_run(repo: Path) -> loop.RunState:
    scanned = scan(repo)
    spec = compile_task("napraw rabat", scanned, None).spec
    compile_id = store.record(scanned.root, "offline", None, spec, None)
    state = loop.start(spec, compile_id, scanned, "codex", None, loop.Limits())
    Path(cart(state.worktree)).write_text(FIXED)
    state = state.model_copy(update={"phase": loop.Phase.VERIFY, "session": "th-1"})
    loop.save(state)
    return state


def test_a_run_another_process_is_driving_cannot_be_resumed_or_dropped(
    repo: Path, fake: Fake
) -> None:
    state = interrupted_run(repo)
    fake.steps({"message": "should not run"})

    with loop.claimed(state.id):
        assert loop.holder(state.id) == os.getpid()
        resumed = CliRunner().invoke(app, ["run", "-C", str(repo), "--resume", str(state.id)])
        dropped = runs_cli(repo, "drop", str(state.id))

    assert resumed.exit_code == 2
    assert "in progress" in resumed.output
    assert dropped.exit_code == 2
    assert Path(state.worktree).exists()
    assert last_run(repo).phase is loop.Phase.VERIFY


def test_a_run_whose_process_died_shows_as_interrupted_and_resumes(repo: Path, fake: Fake) -> None:
    """Also when another program has its process number by now, as after a restart of the Mac:
    a run that looked alive could not be resumed, and cancelling it hit that program."""
    state = interrupted_run(repo)
    loop.lock_path(state.id).parent.mkdir(parents=True, exist_ok=True)
    loop.lock_path(state.id).write_text(str(os.getppid()))

    listing = runs_cli(repo).output
    resumed = CliRunner().invoke(app, ["run", "-C", str(repo), "--resume", str(state.id)])

    assert "interrupted" in listing
    assert f"jamnik run --resume {state.id}" in listing
    assert resumed.exit_code == 0, resumed.output
    assert not loop.lock_path(state.id).exists()


def test_ctrl_c_keeps_the_checkpoint_and_says_how_to_continue(
    repo: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = interrupted_run(repo)

    def interrupt(*_args: object, **_kwargs: object) -> loop.RunState:
        raise KeyboardInterrupt

    monkeypatch.setattr(loop, "drive", interrupt)

    result = CliRunner().invoke(app, ["run", "-C", str(repo), "--resume", str(state.id)])

    assert result.exit_code == 130
    assert f"jamnik run --resume {state.id}" in result.output
    assert last_run(repo).phase is loop.Phase.VERIFY


def test_a_finished_run_can_be_shown_again(repo: Path, fake: Fake) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}, "message": "Rounded half up."})
    assert run(repo, "napraw rabat").exit_code == 0
    state = last_run(repo)

    shown = runs_cli(repo, "show", str(state.id)).output

    assert "confirmed" in shown
    assert "DoD-test" in shown
    assert "agent: Rounded half up." in shown
    assert "src/shop/cart.py" in shown
    assert f"jamnik runs take {state.id}" in shown
    assert str(trace_path(state.id)) in shown.replace("\n", "")
    assert runs_cli(repo, "show", "99").exit_code == 2


def test_a_change_after_verification_is_not_committed(repo: Path, fake: Fake) -> None:
    # The reviewer here stands in for anything that writes after the verdict, such as a
    # process a check left running outside its process group.
    wt = worktree_of(repo)
    fake.steps(
        {"write": {cart(wt): FIXED}},
        {
            "write": {str(Path(wt) / "late.py"): "x = 1\n"},
            "output": {"approve": True, "findings": []},
        },
    )

    run(repo, "napraw rabat na produkcji")

    state = last_run(repo)
    assert state.status is loop.Status.FAILED
    assert "changed after verification" in (state.note or "")
    assert state.commit is None


def test_a_run_changed_after_it_finished_is_not_taken(repo: Path, fake: Fake) -> None:
    worktree = worktree_of(repo)
    fake.steps({"write": {cart(worktree): FIXED}})
    assert run(repo, "napraw rabat").exit_code == 0
    (Path(worktree) / "late.py").write_text("x = 1\n")

    result = runs_cli(repo, "take", str(last_run(repo).id))

    assert result.exit_code == 1
    assert "changed after it was verified" in " ".join(result.output.split())
    assert not (repo / "late.py").exists()


def test_a_run_whose_repository_check_cannot_decide_is_not_verified(
    repo: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jamnik import verify

    (repo / "Makefile").write_text(
        MAKEFILE.replace("test:\n\tgrep -q fixed", "test:\n\tsleep 5; grep -q fixed")
    )
    subprocess.run(["git", "commit", "-qam", "Slow tests"], cwd=repo, check=True)
    monkeypatch.setattr(verify, "TIMEOUT_S", 1)
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "napraw rabat")

    state = last_run(repo)
    assert state.status is loop.Status.INCONCLUSIVE, result.output
    assert "DoD-test: timed out" in (state.note or "")
    assert result.exit_code == 1


def test_stats_say_what_the_checks_caught_and_what_you_kept(repo: Path, fake: Fake) -> None:
    def runs(*args: str):
        return CliRunner().invoke(app, ["runs", *args, "-C", str(repo)])

    wt = worktree_of(repo)
    fake.steps({"write": {cart(wt): BROKEN}}, {"write": {cart(wt): FIXED}})
    assert run(repo, "napraw rabat").exit_code == 0  # refuted once, fixed in the next turn
    assert runs("take", "1").exit_code == 0
    fake.log.unlink()
    fake.steps({"write": {cart(worktree_of(repo)): BROKEN}})
    assert run(repo, "napraw rabat", "--max-rounds", "1").exit_code == 1  # stopped
    fake.log.unlink()
    fake.steps({"write": {cart(worktree_of(repo)): FIXED + "\n# again\n"}})
    assert run(repo, "napraw rabat").exit_code == 0
    assert runs("drop", "3").exit_code == 0

    out = " ".join(runs("stats").output.split())

    assert "3 runs: 1 refuted, 2 verified" in out
    assert "Checks caught the agent's work in 2: 1 fixed by the agent before you saw them" in out
    assert "1 stopped as refuted" in out
    assert "You took 1 and dropped 1." in out
    assert "1 verified runs were dropped" in out


def test_a_headless_agent_settles_open_questions_instead_of_waiting_for_an_answer(
    repo: Path, fake: Fake
) -> None:
    from jamnik.agents import make_agent
    from jamnik.ir import Question

    question = Question(id="Q1", text="Round the discount half up or down?", options=("up", "down"))
    spec = compile_task("napraw rabat", scan(repo), None).spec
    spec = spec.model_copy(update={"questions": (question,)})
    compile_id = store.record(scan(repo).root, "offline", None, spec, None)
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    state = loop.start(spec, compile_id, scan(repo), "codex", None, loop.Limits())
    state = loop.drive(state, spec, make_agent("codex"))

    prompt = fake.calls[0]["stdin"]
    assert "ask the user before acting" not in prompt
    assert "Round the discount half up or down? Nobody can answer during this run" in prompt
    assert "options: up | down" in prompt
    assert state.status is loop.Status.VERIFIED


def test_a_fix_turn_that_changes_nothing_ends_the_run_without_another_turn(
    repo: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): BROKEN}})

    result = run(repo, "napraw rabat", "--max-rounds", "3")

    state = last_run(repo)
    assert len(fake.calls) == 2
    assert (state.status, state.rounds) == (loop.Status.REFUTED, 1)
    assert "the fix turn changed nothing" in (state.note or "")
    assert result.exit_code == 1


def test_a_fix_turn_that_leaves_the_same_failure_ends_the_run(repo: Path, fake: Fake) -> None:
    wt = worktree_of(repo)
    fake.steps(
        {"write": {cart(wt): BROKEN}},
        {"write": {cart(wt): BROKEN + "\n# tried something\n"}},
        {"write": {cart(wt): FIXED}},
    )

    run(repo, "napraw rabat", "--max-rounds", "3")

    state = last_run(repo)
    tails = [r.tail for r in state.bundle.runs] if state.bundle else []
    assert len(fake.calls) == 2, tails
    assert state.status is loop.Status.REFUTED
    assert "same checks failing with the same output" in (state.note or "")


def test_a_fresh_temporary_path_in_the_output_is_still_the_same_failure(
    repo: Path, fake: Fake
) -> None:
    # Each check gets its own TMPDIR, and tools print paths under it (pytest's tmp_path).
    fresh_dir = 'mktemp -d "$${TMPDIR:-/tmp}/t.XXXXXX"; '
    (repo / "Makefile").write_text(MAKEFILE.replace("test:\n\t", "test:\n\t@" + fresh_dir))
    subprocess.run(["git", "commit", "-qam", "Print a temp dir"], cwd=repo, check=True)
    trust.grant(scan(repo))
    wt = worktree_of(repo)
    fake.steps(
        {"write": {cart(wt): BROKEN}},
        {"write": {cart(wt): BROKEN + "\n# tried something\n"}},
        {"write": {cart(wt): FIXED}},
    )

    run(repo, "napraw rabat", "--max-rounds", "3")

    state = last_run(repo)
    tails = [r.tail for r in state.bundle.runs] if state.bundle else []
    assert len(fake.calls) == 2, tails
    assert "same checks failing with the same output" in (state.note or "")


def test_a_fix_turn_that_changes_the_failure_earns_another_turn(repo: Path, fake: Fake) -> None:
    (repo / "Makefile").write_text(
        MAKEFILE.replace("lint:\n\ttrue", "lint:\n\tgrep -q tidy src/shop/cart.py")
    )
    subprocess.run(["git", "commit", "-qam", "Lint wants tidy"], cwd=repo, check=True)
    trust.grant(scan(repo))
    wt = worktree_of(repo)
    fake.steps(
        {"write": {cart(wt): BROKEN}},
        {"write": {cart(wt): FIXED}},  # test passes now, lint still fails: progress
        {"write": {cart(wt): FIXED + "# tidy\n"}},
    )

    result = run(repo, "napraw rabat", "--max-rounds", "3")

    assert len(fake.calls) == 3, result.output
    assert last_run(repo).status is loop.Status.VERIFIED


def test_the_level_is_the_users_choice_or_deep_only_for_high_risk_work(repo: Path) -> None:
    def spec(raw: str):
        return compile_task(raw, scan(repo), None).spec

    high, low = spec("napraw rabat na produkcji"), spec("napraw rabat")

    assert high.risk is Risk.HIGH
    assert low.risk is not Risk.HIGH
    assert loop.level_for(high, None) is VerifyLevel.DEEP
    assert loop.level_for(low, None) is VerifyLevel.STANDARD
    assert loop.level_for(high, VerifyLevel.FAST) is VerifyLevel.FAST
