"""The check sandbox, exercised for real: each test runs a trusted check command that tries
something and asserts what the OS allowed. Enforcement tests need macOS Seatbelt."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from jamnik import sandbox, store, trust, verify
from jamnik.repo import scan

# CI's macOS job sets JAMNIK_TEST_REQUIRE_SEATBELT, so a missing sandbox fails there, not skips.
seatbelt = pytest.mark.skipif(
    not sandbox.available() and not os.environ.get("JAMNIK_TEST_REQUIRE_SEATBELT"),
    reason="needs macOS Seatbelt",
)


def run_check(root: Path, code: str) -> verify.Evidence:
    """Run `code` as the repository's trusted `make test` check."""
    (root / "check.py").write_text(code)
    (root / "Makefile").write_text(f"test:\n\t{sys.executable} check.py\n")
    repo = scan(root)
    trust.grant(repo)
    return verify.run_command("make test", repo)


def write(path: Path) -> str:
    return f"from pathlib import Path\nPath({str(path)!r}).write_text('x')\nprint('wrote')\n"


@seatbelt
def test_a_check_writes_inside_the_repository_and_nowhere_else(
    shop_git: Path, tmp_path: Path
) -> None:
    inside = run_check(shop_git, write(shop_git / "build.out"))
    assert inside.exit_code == 0, inside.tail
    assert inside.sandbox == sandbox.SEATBELT
    assert (shop_git / "build.out").exists()

    outside = tmp_path / "outside.txt"
    denied = run_check(shop_git, write(outside))
    assert denied.exit_code != 0
    assert "Operation not permitted" in denied.tail
    assert not outside.exists()


@seatbelt
@pytest.mark.parametrize("target", [".git/hooks/pre-commit", ".claude/settings.json", ".mcp.json"])
def test_a_check_cannot_write_git_or_agent_configuration(shop_git: Path, target: str) -> None:
    (shop_git / ".claude").mkdir(exist_ok=True)
    evidence = run_check(shop_git, write(shop_git / target))
    assert evidence.exit_code != 0
    assert not (shop_git / target).exists()


@seatbelt
def test_a_check_cannot_write_jamnik_s_store_even_inside_a_cache(
    shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Caches are writable for package managers; a store kept under one must still be protected,
    # or a check could rewrite its own trust record.
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("JAMNIK_HOME", str(home / ".cache" / "jamnik"))
    planted = store.db_path().parent / "planted"
    cached = home / ".cache" / "pip" / "entry"
    cached.parent.mkdir(parents=True)

    assert run_check(shop_git, write(cached)).exit_code == 0
    evidence = run_check(shop_git, write(planted))

    assert evidence.exit_code != 0
    assert not planted.exists()


@seatbelt
def test_a_check_cannot_read_credentials(
    shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh" / "id_ed25519").write_text("PRIVATE")
    monkeypatch.setenv("HOME", str(home))
    code = f"print(open({str(home / '.ssh' / 'id_ed25519')!r}).read())"

    evidence = run_check(shop_git, code)

    assert evidence.exit_code != 0
    assert "PRIVATE" not in evidence.tail


@seatbelt
def test_a_check_has_no_network_but_localhost(shop_git: Path) -> None:
    # 10.255.255.1 is unroutable: unconfined, the connect would time out instead.
    remote = run_check(
        shop_git,
        "import socket\ns = socket.socket()\ns.settimeout(3)\ns.connect(('10.255.255.1', 9))\n",
    )
    assert remote.exit_code != 0
    assert "PermissionError" in remote.tail

    local = run_check(
        shop_git,
        "import socket\nsrv = socket.socket()\nsrv.bind(('127.0.0.1', 0))\nsrv.listen()\n"
        "socket.create_connection(srv.getsockname(), timeout=3)\nprint('ok')\n",
    )
    assert local.exit_code == 0, local.tail


@seatbelt
def test_a_check_gets_its_own_temporary_directory(shop_git: Path) -> None:
    evidence = run_check(
        shop_git,
        "import tempfile, os\nf = tempfile.NamedTemporaryFile(delete=False)\nf.write(b'x')\n"
        "print(os.environ['TMPDIR'])\n",
    )
    assert evidence.exit_code == 0, evidence.tail
    tmp = Path(evidence.tail.strip().splitlines()[-1])
    assert tmp.name.startswith("jamnik-check-")
    assert not tmp.exists(), "the check's temporary directory outlives the check"


@seatbelt
def test_off_runs_checks_unconfined(
    shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(sandbox.MODE_ENV, "off")
    outside = tmp_path / "outside.txt"
    evidence = run_check(shop_git, write(outside))
    assert evidence.exit_code == 0, evidence.tail
    assert evidence.sandbox == sandbox.NONE
    assert outside.exists()


def test_require_refuses_to_run_a_check_unconfined(
    shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(sandbox.MODE_ENV, "require")
    monkeypatch.setattr(sandbox, "available", lambda: False)
    marker = shop_git / "ran"

    evidence = run_check(shop_git, write(marker))

    assert evidence.exit_code is None
    assert "cannot sandbox" in evidence.tail
    assert not marker.exists()
    verdict, _ = verify._from_run(evidence)
    assert verdict is verify.Verdict.INCONCLUSIVE


def test_auto_without_a_sandbox_runs_unconfined_and_says_so(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sandbox, "available", lambda: False)
    evidence = run_check(shop_git, "print('ok')")
    assert evidence.exit_code == 0
    assert evidence.sandbox == sandbox.NONE


def test_an_unknown_mode_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(sandbox.MODE_ENV, "yes")
    with pytest.raises(ValueError, match="JAMNIK_CHECK_SANDBOX"):
        sandbox.mode()


@seatbelt
def test_a_run_s_worktree_inside_the_store_stays_writable(shop_git: Path) -> None:
    worktree = store.db_path().parent / "worktrees" / "shop-1"
    target = worktree / "build.out"
    run_check(shop_git, write(target))  # writes the check and trusts it in the origin

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(shop_git), *args], check=True, capture_output=True)

    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "check")
    trust.grant(scan(shop_git))
    git("worktree", "add", "-q", str(worktree))

    evidence = verify.run_command("make test", scan(worktree))

    assert evidence.exit_code == 0, evidence.tail
    assert target.exists()


@seatbelt
def test_package_managers_are_told_to_work_offline(shop_git: Path) -> None:
    evidence = run_check(shop_git, "import os\nprint(os.environ.get('UV_OFFLINE'))\n")
    assert evidence.tail.strip().endswith("1")


def test_doctor_reports_the_check_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    from jamnik.doctor import Level, _sandbox_finding

    monkeypatch.setattr(sandbox, "available", lambda: True)
    assert _sandbox_finding().level is Level.OK
    monkeypatch.setenv(sandbox.MODE_ENV, "off")
    off = _sandbox_finding()
    assert (off.level, off.fix) == (Level.WARN, f"unset {sandbox.MODE_ENV}")
    monkeypatch.setenv(sandbox.MODE_ENV, "require")
    monkeypatch.setattr(sandbox, "available", lambda: False)
    assert _sandbox_finding().level is Level.FAIL


@seatbelt
def test_a_check_the_sandbox_blocked_is_inconclusive_not_refuted(shop_git: Path) -> None:
    # A refuted check would cost a fix turn the agent cannot use: the code is not at fault.
    evidence = run_check(
        shop_git, "import socket\nsocket.create_connection(('example.invalid', 443), timeout=3)\n"
    )
    verdict, reason = verify._from_run(evidence)
    assert verdict is verify.Verdict.INCONCLUSIVE, evidence.tail
    assert sandbox.MODE_ENV in reason


def test_an_ordinary_failure_stays_refuted() -> None:
    evidence = verify.Evidence(
        command="make test",
        exit_code=1,
        seconds=1,
        tail="AssertionError: 3 != 4",
        sandbox=sandbox.SEATBELT,
    )
    assert verify._from_run(evidence)[0] is verify.Verdict.REFUTED
    unconfined = evidence.model_copy(update={"tail": "Operation not permitted", "sandbox": "none"})
    assert verify._from_run(unconfined)[0] is verify.Verdict.REFUTED
