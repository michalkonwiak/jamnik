"""Capability probes against fake CLIs that answer like the real ones, so no model is called."""

import json
import shutil
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jamnik import capabilities, cli

CLAUDE_HELP = "\n".join(
    f"  {f}  something" for f in capabilities.flags_used("claude")[("claude", "--help")]
)
SECRET_EMAIL = "someone@example.org"


def fake_cli(bin_dir: Path, name: str, answers: dict[str, tuple[int, str]]) -> None:
    script = bin_dir / name
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"answers = {json.dumps(answers)}\n"
        "code, text = answers.get(' '.join(sys.argv[1:]), [2, 'error: unknown command'])\n"
        "print(text)\n"
        "sys.exit(code)\n"
    )
    script.chmod(0o755)


def codex_help(drop: str = "") -> dict[str, tuple[int, str]]:
    answers: dict[str, tuple[int, str]] = {"--version": (0, "codex-cli 9.9.9")}
    for cmd, flags in capabilities.flags_used("codex").items():
        answers[" ".join(cmd[1:])] = (0, "\n".join(f"  {f} <x>" for f in flags if f != drop))
    return answers


@pytest.fixture
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    monkeypatch.setenv("PATH", str(path))
    return path


def test_a_cli_that_lists_every_flag_jamnik_passes_is_supported(bin_dir: Path) -> None:
    fake_cli(bin_dir, "codex", codex_help() | {"login status": (0, "Logged in using ChatGPT")})

    cap = capabilities.probe("codex")

    assert cap.installed
    assert cap.version == "codex-cli 9.9.9"
    assert cap.missing == []
    assert (cap.signed_in, cap.sign_in) == (True, "ChatGPT")


def test_a_flag_removed_in_a_cli_release_is_reported_before_a_run(bin_dir: Path) -> None:
    fake_cli(bin_dir, "codex", codex_help(drop="--ignore-user-config"))

    cap = capabilities.probe("codex")

    assert cap.missing == ["--ignore-user-config"]
    assert cap.signed_in is None


def test_sign_in_keeps_the_state_and_method_and_drops_account_details(bin_dir: Path) -> None:
    status = {"loggedIn": False, "authMethod": "none", "email": SECRET_EMAIL, "orgName": "Org"}
    fake_cli(
        bin_dir,
        "claude",
        {
            "--version": (0, "2.9.9 (Claude Code)"),
            "--help": (0, CLAUDE_HELP),
            "auth status --json": (1, json.dumps(status)),
        },
    )

    cap = capabilities.probe("claude")

    assert (cap.signed_in, cap.missing) == (False, [])
    assert SECRET_EMAIL not in cap.model_dump_json()
    assert "Org" not in cap.model_dump_json()


def test_a_missing_cli_is_not_installed(bin_dir: Path) -> None:
    assert capabilities.probe("claude") == capabilities.Capability(name="claude", installed=False)


def test_flags_used_follow_the_adapters() -> None:
    assert "--strict-mcp-config" in capabilities.flags_used("claude")[("claude", "--help")]
    codex = capabilities.flags_used("codex")
    assert "--no-subagents" in codex[("codex", "exec", "--help")]
    assert "--no-subagents" not in codex[("codex", "exec", "resume", "--help")]
    assert codex[("codex", "sandbox", "--help")] == ["--permission-profile"]


def test_doctor_names_the_missing_flag_and_the_sign_in_command(
    shop_git: Path, bin_dir: Path
) -> None:
    fake_cli(bin_dir, "codex", codex_help(drop="--json") | {"login status": (1, "Not logged in")})
    fake_cli(
        bin_dir,
        "claude",
        {
            "--version": (0, "2.9.9 (Claude Code)"),
            "--help": (0, CLAUDE_HELP),
            "auth status --json": (1, json.dumps({"loggedIn": False})),
        },
    )
    git = shutil.which("git", path="/usr/bin:/opt/homebrew/bin:/usr/local/bin")
    assert git
    (bin_dir / "git").symlink_to(git)

    out = CliRunner().invoke(cli.app, ["doctor", "-C", str(shop_git)]).output

    assert "does not list --json" in out
    assert "claude auth login" in out
