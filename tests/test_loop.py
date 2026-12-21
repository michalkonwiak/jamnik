"""The headless loop against fake agent CLIs. No test here starts a real model session."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from jamnik import loop, store
from jamnik.agents import ClaudeAgent
from jamnik.cli import app
from jamnik.compiler import compile_task
from jamnik.repo import scan
from jamnik.trace import trace_path

# `make test` passes once cart.py says "fixed"; lint and typecheck always pass.
MAKEFILE = "test:\n\tgrep -q fixed src/shop/cart.py\nlint:\n\ttrue\ntypecheck:\n\ttrue\n"

FAKE = r'''#!{python}
"""A fake `codex`/`claude`: logs each call, applies the next scripted step, prints JSON."""
import json, os, sys
from pathlib import Path

log = Path(os.environ["FAKE_LOG"])
steps = json.loads(Path(os.environ["FAKE_SCRIPT"]).read_text())
calls = log.read_text().splitlines() if log.exists() else []
args = sys.argv[1:]
stdin = sys.stdin.read()
with log.open("a") as f:
    f.write(json.dumps({{"argv": args, "stdin": stdin, "cwd": os.getcwd()}}) + "\n")
step = steps[min(len(calls), len(steps) - 1)]
for path, text in step.get("write", {{}}).items():
    Path(path).write_text(text)
if "-o" in args:
    Path(args[args.index("-o") + 1]).write_text(json.dumps(step["output"]))
name = Path(sys.argv[0]).name
tokens = step.get("tokens", 100)
if name == "claude":
    print(json.dumps({{"result": step.get("message", "done"), "session_id": "sess-1",
                      "is_error": False, "total_cost_usd": 0.01,
                      "usage": {{"input_tokens": tokens, "output_tokens": 10}}}}))
else:
    print(json.dumps({{"type": "thread.started", "thread_id": "th-1"}}))
    print(json.dumps({{"type": "item.completed",
                      "item": {{"type": "agent_message", "text": step.get("message", "done")}}}}))
    print(json.dumps({{"type": "turn.completed",
                      "usage": {{"input_tokens": tokens, "output_tokens": 10}}}}))
'''

BROKEN = "def apply_discount(total_cents: int, percent: int) -> int:\n    return total_cents\n"
FIXED = "# fixed\n" + BROKEN


@pytest.fixture
def repo(shop_git: Path) -> Path:
    (shop_git / "Makefile").write_text(MAKEFILE)
    subprocess.run(["git", "add", "-A"], cwd=shop_git, check=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "Add checks"],
        cwd=shop_git,
        check=True,
    )
    return shop_git


class Fake:
    def __init__(self, bin_dir: Path) -> None:
        self.log = bin_dir / "calls.jsonl"
        self.script = bin_dir / "script.json"

    def steps(self, *steps: dict[str, Any]) -> None:
        self.script.write_text(json.dumps(list(steps)))

    @property
    def calls(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fake:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("codex", "claude"):
        exe = bin_dir / name
        exe.write_text(FAKE.format(python=sys.executable))
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(bin_dir / "calls.jsonl"))
    monkeypatch.setenv("FAKE_SCRIPT", str(bin_dir / "script.json"))
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@t")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@t")
    return Fake(bin_dir)


def cart(worktree: str) -> str:
    return str(Path(worktree) / "src/shop/cart.py")


def run(repo: Path, *args: str):
    return CliRunner().invoke(app, ["run", "--headless", "-a", "codex", "-C", str(repo), *args])


def last_run(repo: Path) -> loop.RunState:
    return loop.RunState.model_validate_json(store.runs(scan(repo).root, 1)[0])


def worktree_of(repo: Path) -> str:
    """The worktree the next run will use, so scripted steps can write into it."""
    with store.connect() as conn:
        next_id = (conn.execute("SELECT COALESCE(MAX(id), 0) FROM runs").fetchone()[0]) + 1
    return str(loop.worktree_root() / f"{repo.name}-{next_id}")


def test_a_refuted_check_goes_back_to_the_same_session_until_it_passes(
    repo: Path, fake: Fake
) -> None:
    wt = worktree_of(repo)
    fake.steps({"write": {cart(wt): BROKEN}}, {"write": {cart(wt): FIXED}})

    result = run(repo, "napraw rabat w apply_discount")

    assert result.exit_code == 0, result.output
    first, second = fake.calls
    assert Path(first["cwd"]).resolve() == Path(wt).resolve()
    assert "--sandbox" in first["argv"]
    assert "workspace-write" in first["argv"]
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
    assert f"the uncommitted work is in {state.worktree}" in result.output.replace("\n", "")


def test_a_check_that_failed_before_the_run_is_flagged_as_such(repo: Path, fake: Fake) -> None:
    (repo / "Makefile").write_text(MAKEFILE.replace("lint:\n\ttrue", "lint:\n\tfalse"))
    subprocess.run(["git", "commit", "-qam", "Break lint"], cwd=repo, check=True)
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "napraw rabat", "--max-rounds", "1")

    assert result.exit_code == 1
    assert "also failed before your change" in fake.calls[1]["stdin"]
    assert last_run(repo).preexisting == ["DoD-test", "DoD-lint"]
    assert "failed before the run too: DoD-test, DoD-lint" in result.output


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


def test_a_high_risk_change_is_reviewed_and_findings_go_back_to_the_agent(
    repo: Path, fake: Fake
) -> None:
    wt = worktree_of(repo)
    review = {"approve": False, "findings": [{"file": "src/shop/cart.py", "problem": "no test"}]}
    fake.steps(
        {"write": {cart(wt): FIXED}},
        {"output": review},
        {"message": "added the test"},
    )

    result = run(repo, "napraw rabat na produkcji")

    assert result.exit_code == 0, result.output
    execute, reviewer, fix = fake.calls
    assert "stop for approval" not in execute["stdin"]
    assert "No one approves it mid-run" in execute["stdin"]
    assert "read-only" in reviewer["argv"]
    assert "+# fixed" in reviewer["stdin"]
    assert "resume" in fix["argv"]
    assert "src/shop/cart.py: no test" in fix["stdin"]
    state = last_run(repo)
    assert state.review is not None
    assert not state.review.approve
    assert state.status is loop.Status.VERIFIED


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
    assert state.status is loop.Status.INCONCLUSIVE
    assert "Plan: migrate keys" in result.output


def test_low_risk_work_that_passes_costs_one_agent_turn(repo: Path, fake: Fake) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})

    result = run(repo, "napraw rabat")

    assert result.exit_code == 0, result.output
    assert len(fake.calls) == 1
    state = last_run(repo)
    spans = [json.loads(line)["name"] for line in trace_path(state.id).read_text().splitlines()]
    assert spans == ["jamnik.baseline", "jamnik.execute", "jamnik.verify", "jamnik.finish"]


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
    loop.lock_path(state.id).parent.mkdir(parents=True, exist_ok=True)
    loop.lock_path(state.id).write_text(str(os.getpid()))
    fake.steps({"message": "should not run"})

    resumed = CliRunner().invoke(app, ["run", "-C", str(repo), "--resume", str(state.id)])
    dropped = runs_cli(repo, "drop", str(state.id))

    assert resumed.exit_code == 2
    assert "in progress" in resumed.output
    assert dropped.exit_code == 2
    assert Path(state.worktree).exists()
    assert last_run(repo).phase is loop.Phase.VERIFY


def test_a_run_whose_process_died_shows_as_interrupted_and_resumes(repo: Path, fake: Fake) -> None:
    state = interrupted_run(repo)
    dead = subprocess.Popen(["true"])
    dead.wait()
    loop.lock_path(state.id).parent.mkdir(parents=True, exist_ok=True)
    loop.lock_path(state.id).write_text(str(dead.pid))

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
