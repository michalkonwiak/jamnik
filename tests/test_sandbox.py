"""The check sandbox, exercised for real: each test runs a trusted check command that tries
something and asserts what the OS allowed. Enforcement tests need macOS Seatbelt."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from jamnik import sandbox, store, trust, verify
from jamnik.repo import scan

# CI's macOS job sets JAMNIK_TEST_REQUIRE_SEATBELT, so a missing sandbox fails there, not skips.
seatbelt = pytest.mark.skipif(
    not sandbox.available() and not os.environ.get("JAMNIK_TEST_REQUIRE_SEATBELT"),
    reason="needs macOS Seatbelt",
)


# The system interpreter: JAMNIK's own virtualenv lives in another project, which a confined
# check may not read.
PYTHON = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable


def run_check(root: Path, code: str) -> verify.Evidence:
    """Run `code` as the repository's trusted `make test` check."""
    (root / "check.py").write_text(code)
    (root / "Makefile").write_text(f"test:\n\t{PYTHON} check.py\n")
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


@seatbelt
def test_a_check_reads_toolchains_but_not_the_rest_of_home(
    shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    (home / ".cargo").mkdir(parents=True)
    (home / ".cargo" / "env").write_text("TOOLCHAIN")
    (home / ".zsh_history").write_text("export GITHUB_TOKEN=HISTORY")
    (home / "other-project").mkdir()
    (home / "other-project" / "notes.txt").write_text("PRIVATE")
    monkeypatch.setenv("HOME", str(home))

    toolchain = run_check(shop_git, f"print(open({str(home / '.cargo' / 'env')!r}).read())")
    assert toolchain.exit_code == 0, toolchain.tail
    for private in (home / ".zsh_history", home / "other-project" / "notes.txt"):
        evidence = run_check(shop_git, f"print(open({str(private)!r}).read())")
        assert evidence.exit_code != 0
        assert "HISTORY" not in evidence.tail
        assert "PRIVATE" not in evidence.tail


@seatbelt
def test_a_check_cannot_reach_the_keychain(shop_git: Path) -> None:
    # Unconfined, `security list-keychains` prints the user's keychains and exits 0.
    evidence = run_check(
        shop_git,
        "import subprocess, sys\n"
        "sys.exit(subprocess.run(['/usr/bin/security', 'list-keychains']).returncode)\n",
    )
    assert evidence.exit_code != 0


def test_nothing_a_check_leaves_running_outlives_it(shop_git: Path) -> None:
    late = shop_git / "late"
    evidence = run_check(
        shop_git,
        "import subprocess\n"
        f"subprocess.Popen(['/bin/sh', '-c', 'sleep 1; touch {late}'],"
        " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\nprint('left a child')\n",
    )
    assert evidence.exit_code == 0, evidence.tail
    time.sleep(2)
    assert not late.exists(), "a process the check started changed the tree after the verdict"


def test_a_timed_out_check_is_killed_with_its_children(shop_git: Path) -> None:
    late = shop_git / "late"
    (shop_git / "check.py").write_text(
        "import subprocess, time\n"
        f"subprocess.Popen(['/bin/sh', '-c', 'sleep 2; touch {late}'])\ntime.sleep(30)\n"
    )
    (shop_git / "Makefile").write_text(f"test:\n\t{PYTHON} check.py\n")
    repo = scan(shop_git)
    trust.grant(repo)

    evidence = verify.run_command("make test", repo, timeout=1)

    assert evidence.timed_out
    assert evidence.seconds < 10
    time.sleep(3)
    assert not late.exists()


def test_a_check_gets_no_input_and_no_terminal(shop_git: Path) -> None:
    # JAMNIK's own stdin holds what a user might type; the check must not see it.
    read, write_end = os.pipe()
    os.write(write_end, b"typed by the user\n")
    os.close(write_end)
    saved = os.dup(0)
    os.dup2(read, 0)
    try:
        evidence = run_check(
            shop_git,
            "import os, sys\nprint(repr(sys.stdin.read()))\n"
            "try:\n    os.open('/dev/tty', os.O_RDWR)\n    print('tty')\n"
            "except OSError:\n    print('no tty')\n",
        )
    finally:
        os.dup2(saved, 0)
        os.close(saved)
        os.close(read)
    assert evidence.exit_code == 0, evidence.tail
    assert evidence.tail.splitlines()[-2:] == ["''", "no tty"]


def test_secrets_a_check_prints_are_masked(shop_git: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "local-test-value-1234")
    monkeypatch.setenv("POSTGRES_PASSWORD", "hunter2-but-longer")
    evidence = run_check(
        shop_git,
        "import os\nprint(os.environ['GITHUB_TOKEN'], os.environ['POSTGRES_PASSWORD'])\n"
        "print('ghp_' + 'a' * 36)\n",
    )
    assert evidence.exit_code == 0, evidence.tail
    assert "local-test-value-1234" not in evidence.tail
    assert "hunter2-but-longer" not in evidence.tail
    assert "ghp_" not in evidence.tail
    assert "[redacted GITHUB_TOKEN]" in evidence.tail


def test_without_a_sandbox_every_surface_says_checks_are_unconfined(
    shop_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from jamnik.cli import app
    from jamnik.doctor import Level, _sandbox_finding

    monkeypatch.setattr(sandbox, "available", lambda: False)
    runner = CliRunner()

    shown = runner.invoke(app, ["trust", "-C", str(shop_git), "--show"])
    assert "WITHOUT a sandbox" in " ".join(shown.output.split())

    finding = _sandbox_finding()
    assert finding.level is Level.WARN
    assert "WITHOUT a sandbox" in finding.detail

    trust.grant(scan(shop_git))
    assert runner.invoke(app, ["compile", "-C", str(shop_git), "napraw rabat"]).exit_code == 0
    verified = runner.invoke(app, ["verify", "-C", str(shop_git)])
    assert "WITHOUT a sandbox" in " ".join(verified.output.split())
    assert "in the macOS sandbox" not in verified.output


def test_a_harmless_xcrun_cache_denial_does_not_hide_a_failing_check() -> None:
    tail = (
        "make: error: couldn't create cache file '/var/folders/sf/x/T/xcrun_db-ycNo' "
        "(errno=Operation not permitted)\nmake: *** [lint] Error 1\n"
    )

    assert sandbox.blocked(tail) is None
    assert sandbox.blocked(tail + "curl: (6) Could not resolve host: example.com\n")
    assert sandbox.blocked("open /Users/me/.ssh/id_ed25519: Operation not permitted\n")
