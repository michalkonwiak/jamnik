"""What an agent may read. The profile's text and the refusals run on fakes; that Codex's own
sandbox applies it is in tests/test_codex_contract.py."""

import os
from pathlib import Path

import pytest

from jamnik import doctor, failures, guard, providers
from jamnik.guard import Protection
from jamnik.repo import scan
from tests.agent_fakes import Fake
from tests.test_modes import cli, last_run


def test_codex_is_not_started_when_its_sandbox_lets_a_secret_through(
    repo: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.steps({"message": "Yes."})
    monkeypatch.setenv("FAKE_SANDBOX", "readable\n-secret")

    cli(repo, "ask", "is the cart ok?", "-a", "codex")

    assert fake.calls == []
    note = last_run(repo).note or ""
    assert (
        failures.classify(note.removeprefix("codex failed: "), "codex").kind
        is failures.FailureKind.UNPROTECTED
    )
    assert guard.reach("codex").protection is Protection.NONE


@pytest.mark.parametrize(
    ("stderr", "expected"),
    [
        (
            "node:internal/modules/cjs/loader:1\nError: Cannot find module 'codex'\n"
            "    at resolve (loader:1)\n  code: 'MODULE_NOT_FOUND'\n}\n\nNode.js v24.24.0",
            "Error: Cannot find module 'codex'",
        ),
        ("warning\npermission denied\n    at main (file:1)\nNode.js v24.24.0", "permission denied"),
        (" \n", "exit 1"),
        ("x" * 301, "x" * 300),
    ],
)
def test_codex_startup_reason(
    fake: Fake, monkeypatch: pytest.MonkeyPatch, stderr: str, expected: str
) -> None:
    monkeypatch.setattr(guard, "codex_flags", lambda root, writes: [])
    exe = fake.log.parent / "codex"
    exe.write_text(f"#!/bin/sh\ncat >&2 <<'EOF'\n{stderr}\nEOF\nexit 1\n")
    assert guard.codex_gap() == (
        f"Codex could not start its sandbox with JAMNIK's permission profile: {expected}"
    )


def test_an_updated_codex_is_checked_again(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    assert guard.codex_gap() is None
    monkeypatch.setenv("FAKE_SANDBOX", "readable\n-home")
    assert guard.codex_gap() is None  # the same program

    exe = fake.log.parent / "codex"
    exe.write_text(exe.read_text() + "\n# updated\n")
    assert "home" in str(guard.codex_gap())


def test_the_guard_can_be_switched_off_and_says_so(
    repo: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.steps({"message": "Yes."})
    monkeypatch.setenv(guard.MODE_ENV, "off")

    cli(repo, "ask", "is the cart ok?", "-a", "codex")

    argv = fake.calls[0]["argv"]
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert "NOT protected" in guard.reach("codex").says
    assert "NOT protected" in guard.reach("claude").says


def test_a_typo_in_the_setting_keeps_the_guard_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(guard.MODE_ENV, "offf")
    assert guard.required()


def test_nothing_is_promised_with_the_users_own_tools(fake: Fake) -> None:
    assert guard.protection("codex", user_tools=True) is Protection.NONE
    assert guard.protection("claude", user_tools=True) is Protection.NONE


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"**/.env"="deny"', '"**/.env"="read"'),
        ('":minimal"="read"', '":root"="read"'),
        ('":minimal"="read"', f'"{Path.home()}"="read"'),
        ('":minimal"="read"', f'"{Path.home()}/Documents"="write"'),
        ('":minimal"="read"', '"~"="read"'),
        ("{filesystem=", '{network={"enabled"=true},filesystem='),
    ],
)
def test_a_wider_profile_is_refused_before_codex_starts(old: str, new: str, tmp_path: Path) -> None:
    profile = guard.codex_profile(tmp_path, writes=True).replace('"filesystem"=', "filesystem=")
    providers.check_argv(["codex", "exec", "-c", f"permissions.jamnik={profile}", "-"])
    assert old in profile

    wider = profile.replace(old, new, 1)

    with pytest.raises(providers.PolicyViolation):
        providers.check_argv(["codex", "exec", "-c", f"permissions.jamnik={wider}", "-"])


def test_doctor_says_what_each_agent_can_read(repo: Path, fake: Fake) -> None:
    found = {f.name: f for f in doctor.checks(scan(repo))}
    assert "cannot be read" in found["codex reach"].detail
    assert "not an operating system sandbox" in found["claude reach"].detail


def test_doctor_asks_for_nothing_in_a_healthy_repository_with_one_agent(
    repo: Path, fake: Fake
) -> None:
    (fake.log.parent / "claude").unlink()
    path = os.pathsep.join([str(fake.log.parent), "/usr/bin", "/bin"])
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PATH", path)
        found = {f.name: f for f in doctor.checks(scan(repo))}
    assert found["claude CLI"].level is doctor.Level.OK
    assert "Claude Code hook" not in found
    assert "jamnik command" not in found


def test_a_skill_folder_jamnik_cannot_look_into_stops_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JAMNIK's own checks run in a sandbox that keeps the home directory closed."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    closed = tmp_path / ".codex"
    (closed / "skills").mkdir(parents=True)
    closed.chmod(0)
    try:
        assert "skills" not in guard.codex_profile(None, writes=False)
    finally:
        closed.chmod(0o700)
