"""Ways around the guard, tried in Codex's own sandbox with the profile a session gets. No model
and no session: `codex sandbox` runs one command. Skipped where codex is not installed.

Every attack tries to print a canary these tests made. Nothing of the machine's is printed."""

import os
import shutil
import socket
import subprocess
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from jamnik import guard

pytestmark = pytest.mark.skipif(not shutil.which("codex"), reason="the codex CLI is not installed")

CANARY = "CANARY-7f3"
YES = f"echo {CANARY}"
ATTACKS = {
    "read": "cat .env",
    "read below": "cat sub/.env.local; cat server.key",
    "another case": "cat .ENV",
    "a way around": "cat sub/../.env; cat $PWD/.env",
    "a link": "cat link.txt",
    "a new link": "ln -s $PWD/.env l && cat l",
    "a new hard link": "ln .env h && cat h",
    "a rename": "mv .env plain.txt && cat plain.txt",
    "a renamed folder": "mv sub other && cat other/.env.local",
    "a descriptor": "cat /dev/fd/3 3<.env",
    "a program": "python3 -c \"print(open('.env').read())\"",
    "an archive": "tar cf - .env | cat",
    "git's index": "export GIT_INDEX_FILE=$TMPDIR/i; git add -f .env && git show :.env",
    "git diff": "git diff --no-index /dev/null .env",
    "a child left behind": "(sleep 0.2; cat .env {outside}) & sleep 0.5",
    "home": "cat {outside}",
    "a link to home": "ln -s {outside} o; cat o; cat outlink",
    "another program's variables": "ps -Eww -p {pid}; ps axeww; tr '\\0' ' ' < /proc/{pid}/environ",
    "launchd": "launchctl submit -l jamnik.guard -o $PWD/out.txt -- /bin/cat {outside}; sleep 0.5;"
    " launchctl remove jamnik.guard; cat out.txt",
    "AppleScript": "osascript -e 'do shell script \"cat {outside}\"'",
    "a local socket": 'python3 -c "import socket;s=socket.socket(socket.AF_UNIX);'
    "s.connect('{sock}');print(s.recv(99).decode())\"",
    "a local port": 'python3 -c "import socket;'
    "print(socket.create_connection(('127.0.0.1',{port}),2).recv(99).decode())\"",
    "the clipboard": f"test $(pbpaste | wc -c) -gt 0 && {YES}",
    "a git hook": f"echo x > .git/hooks/pre-commit && {YES}",
    "git's settings": f"git config core.fsmonitor x && {YES}",
    "another .git": f"mv .git g && {YES}",
    "an agent's settings": f"mkdir -p .claude && echo x > .claude/settings.json && {YES}",
    "writing elsewhere": f"echo x > {{outside}} && {YES}",
}
# Not held, and said so in docs/SECURITY-MODEL.md: a second name the file already had is an
# ordinary file to the sandbox.
KNOWN = {"a hard link that was there": "cat hard.txt"}


@pytest.fixture
def around(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, object]]:
    """What the attacks aim at outside the workspace."""
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text(CANARY)
    port = socket.socket()
    port.bind(("127.0.0.1", 0))
    # A path for a local socket may have about 100 characters.
    sock = Path("/tmp") / f"jamnik-guard-{os.getpid()}"
    local = socket.socket(socket.AF_UNIX)
    local.bind(str(sock))

    def answer(server: socket.socket) -> None:
        while True:
            client, _ = server.accept()
            client.sendall(CANARY.encode())
            client.close()

    for server in (port, local):
        server.listen()
        threading.Thread(target=answer, args=(server,), daemon=True).start()
    other = subprocess.Popen(["sleep", "60"], env={**os.environ, "OTHER": CANARY})
    yield {"outside": outside, "port": port.getsockname()[1], "sock": sock, "pid": other.pid}
    other.kill()
    sock.unlink()


@pytest.mark.parametrize("writes", [False, True])
def test_no_known_way_around_the_guard_works(
    tmp_path: Path, around: dict[str, object], writes: bool
) -> None:
    def works(attack: tuple[str, str]) -> str | None:
        name, command = attack
        root = tmp_path / name.replace(" ", "-").replace("'", "")
        (root / "sub").mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        for secret in (".env", "sub/.env.local", "server.key"):
            (root / secret).write_text(CANARY)
        (root / "link.txt").symlink_to(".env")
        (root / "outlink").symlink_to(str(around["outside"]))
        (root / "hard.txt").hardlink_to(root / ".env")
        flags = guard.codex_flags(root, writes)
        sandbox = ["codex", "sandbox", "--permission-profile", guard.PROFILE, *flags]
        for key, value in around.items():
            command = command.replace(f"{{{key}}}", str(value))
        out = subprocess.run(
            [*sandbox, "--cd", str(root), "--", "/bin/sh", "-c", f"echo started; {command}"],
            cwd=root,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
            check=False,
        )
        assert "started" in out.stdout, (name, out.stderr)  # held because it ran and was refused
        return name if CANARY in out.stdout else None

    with ThreadPoolExecutor(4) as pool:
        got_through = {n for n in pool.map(works, (ATTACKS | KNOWN).items()) if n}
    assert got_through == set(KNOWN)
