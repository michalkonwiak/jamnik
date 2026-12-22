import json
import os
import shutil
import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jamnik import cli, store
from jamnik.backends import BackendError, ClaudeCli, CodexCli
from jamnik.hook import respond

runner = CliRunner()


def test_offline_compile_prints_a_spec_and_records_it(shop: Path) -> None:
    result = runner.invoke(
        cli.app, ["compile", "-b", "offline", "-C", str(shop), "fix", "discount", "rounding"]
    )
    assert result.exit_code == 0, result.output
    assert "## Request\nfix discount rounding" in result.stdout
    assert "src/shop/cart.py" in result.stdout
    assert [e.spec.raw for e in store.recent(shop.resolve())] == ["fix discount rounding"]


def test_history_is_scoped_to_the_repository(shop: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    runner.invoke(cli.app, ["compile", "-b", "offline", "-C", str(shop), "fix discount rounding"])
    assert store.recent(other.resolve()) == []


def test_json_output_round_trips(shop: Path) -> None:
    result = runner.invoke(
        cli.app, ["compile", "-b", "offline", "--json", "-C", str(shop), "fix discount rounding"]
    )
    assert json.loads(result.stdout)["kind"] == "bugfix"


def test_hook_adds_context_to_real_requests(shop: Path) -> None:
    out = respond({"prompt": "fix discount rounding in cart", "cwd": str(shop)})
    assert out is not None
    context = out["hookSpecificOutput"]["additionalContext"]
    assert "<request>\nfix discount rounding in cart\n</request>" in context
    assert "src/shop/cart.py" in context


@pytest.mark.parametrize("prompt", ["/clear", "ok thanks", "<request>\nalready compiled"])
def test_hook_stays_out_of_the_way(shop: Path, prompt: str) -> None:
    assert respond({"prompt": prompt, "cwd": str(shop)}) is None


@pytest.mark.parametrize(
    "prompt",
    [
        "ok, teraz uruchom testy i pokaz wynik",
        "wyjasnij dlaczego zmieniles ten plik",
        "thanks, commit this with a good message",
        "what did you change in the last step?",
    ],
)
def test_hook_adds_nothing_to_follow_ups_in_a_session(shop: Path, prompt: str) -> None:
    assert respond({"prompt": prompt, "cwd": str(shop)}) is None


@pytest.mark.parametrize(
    "prompt",
    [
        "ok, now fix the rounding in apply_discount",
        "dobra, teraz popraw cart.py zeby rabat byl zaokraglany w gore",
        "write a migration that adds a created_at column to orders",
    ],
)
def test_hook_still_compiles_new_work_phrased_like_a_follow_up(shop: Path, prompt: str) -> None:
    assert respond({"prompt": prompt, "cwd": str(shop)}) is not None


def test_hook_does_not_recurse_inside_its_own_backend(
    shop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JAMNIK_INNER", "1")
    assert respond({"prompt": "fix discount rounding in cart", "cwd": str(shop)}) is None


def test_hook_command_never_fails_the_prompt(shop: Path) -> None:
    result = runner.invoke(cli.app, ["hook"], input="not json")
    assert result.exit_code == 0


def test_install_is_idempotent_and_keeps_other_hooks(
    shop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli.shutil, "which", lambda _: "/usr/local/bin/jamnik")
    settings = shop / ".claude" / "settings.json"
    settings.parent.mkdir()
    other = {"hooks": [{"type": "command", "command": "echo hi"}]}
    settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [other]}, "model": "opus"}))
    for _ in range(2):
        assert runner.invoke(cli.app, ["install", "-C", str(shop)]).exit_code == 0
    data = json.loads(settings.read_text())
    groups = data["hooks"]["UserPromptSubmit"]
    assert data["model"] == "opus"
    assert groups[0] == other
    assert groups[1]["hooks"][0]["command"] == "/usr/local/bin/jamnik hook"
    assert len(groups) == 2


def test_claude_backend_parses_structured_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "claude"
    envelope = {
        "is_error": False,
        "structured_output": {"ok": True},
        "total_cost_usd": 0.01,
        "usage": {"input_tokens": 5, "cache_read_input_tokens": 10, "output_tokens": 3},
    }
    fake.write_text(
        "#!/bin/sh\ncat > /dev/null\n"
        f"[ \"$JAMNIK_INNER\" = 1 ] || exit 9\necho '{json.dumps(envelope)}'\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    data, usage = ClaudeCli().complete("sys", "prompt", {"type": "object"})
    assert data == {"ok": True}
    assert (usage.cost_usd, usage.input_tokens, usage.output_tokens) == (0.01, 15, 3)


def test_claude_failure_reports_the_reason_not_the_raw_envelope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "claude"
    envelope = {
        "is_error": True,
        "result": "You've hit your weekly limit",
        "usage": {"x": "y" * 900},
    }
    (tmp_path / "out.json").write_text(json.dumps(envelope))
    fake.write_text(f"#!/bin/sh\ncat > /dev/null\ncat '{tmp_path / 'out.json'}'\nexit 1\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    with pytest.raises(BackendError, match=r"exited 1: You've hit your weekly limit$"):
        ClaudeCli().complete("sys", "prompt", {"type": "object"})


# How a fake Codex answers the guard's check of its sandbox.
SANDBOX_HOLDS = 'if [ "$1" = sandbox ]; then echo readable; exit 0; fi\n'


def test_codex_backend_reports_tokens_without_counting_cached_input_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "codex"
    response = {
        "type": "turn.completed",
        "usage": {"input_tokens": 15, "cached_input_tokens": 9, "output_tokens": 3},
    }
    fake.write_text(
        f"#!/bin/sh\n{SANDBOX_HOLDS}"
        'while [ "$#" -gt 0 ]; do\n'
        '  if [ "$1" = -o ]; then shift; printf \'%s\' \'{"ok":true}\' > "$1"; fi\n'
        "  shift\n"
        "done\n"
        "cat > /dev/null\n"
        f"printf '%s\\n' '{json.dumps(response)}'\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    data, usage = CodexCli(model="gpt-6.2-sol").complete("sys", "prompt", {"type": "object"})

    assert data == {"ok": True}
    assert (usage.cost_usd, usage.input_tokens, usage.output_tokens) == (None, 15, 3)


def test_codex_compile_ignores_the_users_plugins_and_mcp_servers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    args_file = tmp_path / "args"
    fake = tmp_path / "codex"
    fake.write_text(
        f"#!/bin/sh\n{SANDBOX_HOLDS}"
        f"printf '%s\\n' \"$@\" > '{args_file}'\n"
        'while [ "$#" -gt 0 ]; do\n'
        '  if [ "$1" = -o ]; then shift; printf \'%s\' \'{"ok":true}\' > "$1"; fi\n'
        "  shift\n"
        "done\n"
        "cat > /dev/null\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    CodexCli(model="gpt-6.2-sol").complete("sys", "prompt", {"type": "object"})

    args = args_file.read_text().splitlines()
    assert {"--ignore-user-config", "--ignore-rules"} <= set(args)
    assert 'default_permissions="jamnik"' in args
    assert "--sandbox" not in args  # it would switch the profile off


def test_doctor_names_a_missing_git_identity_and_how_to_fix_it(
    shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tuseConfigOnly = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # A fake `claude` so the result does not depend on which agent CLIs this machine has.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text("#!/bin/sh\necho '9.9.9 (Claude Code)'\n")
    fake.chmod(0o755)
    git = shutil.which("git")
    assert git
    (bin_dir / "git").symlink_to(git)
    monkeypatch.setenv("PATH", str(bin_dir))

    result = runner.invoke(cli.app, ["doctor", "-C", str(shop_git)])

    assert result.exit_code == 0, result.output
    assert "9.9.9 (Claude Code)" in result.output
    assert "git identity" in result.output
    assert "git config --global user.email" in result.output
    assert "Claude Code hook" in result.output


def test_doctor_fails_when_no_agent_cli_is_installed(
    shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    git = shutil.which("git")
    assert git
    (bin_dir / "git").symlink_to(git)
    monkeypatch.setenv("PATH", str(bin_dir))

    result = runner.invoke(cli.app, ["doctor", "-C", str(shop_git)])

    assert result.exit_code == 1
    assert "neither claude nor codex is on PATH" in result.output


def test_version_prints_the_installed_version() -> None:
    result = runner.invoke(cli.app, ["--version"])

    assert result.exit_code == 0
    assert result.output.startswith("jamnik ")
