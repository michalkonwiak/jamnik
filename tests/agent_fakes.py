"""Fake `codex` and `claude` executables and a repository with checks, for tests that drive
the headless loop. No test that uses them starts a real model session."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from jamnik import loop, store, trust
from jamnik.repo import scan

# `make test` passes once cart.py says "fixed"; lint and typecheck always pass.
MAKEFILE = "test:\n\tgrep -q fixed src/shop/cart.py\nlint:\n\ttrue\ntypecheck:\n\ttrue\n"

FAKE = r'''#!{python}
"""A fake `codex`/`claude`: logs each call, applies the next scripted step, prints JSON."""
import json, os, sys
from pathlib import Path

if sys.argv[1:3] in (["auth", "status"], ["login", "status"]):  # not a session either
    sys.exit(3)  # it cannot say
if sys.argv[1:2] == ["sandbox"]:  # the guard's check of the permission profile; not a session
    print(os.environ.get("FAKE_SANDBOX", "readable"))
    sys.exit(0)
log = Path(os.environ["FAKE_LOG"])
steps = json.loads(Path(os.environ["FAKE_SCRIPT"]).read_text())
calls = log.read_text().splitlines() if log.exists() else []
args = sys.argv[1:]
stdin = sys.stdin.read()
with log.open("a") as f:
    f.write(json.dumps({{"argv": args, "stdin": stdin, "cwd": os.getcwd()}}) + "\n")
step = steps[min(len(calls), len(steps) - 1)]
if step.get("sleep"):
    import time
    time.sleep(step["sleep"])
if step.get("fail"):
    sys.stderr.write(step["fail"])
    sys.exit(1)
for path, text in step.get("write", {{}}).items():
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text)
for path, data in step.get("bytes", {{}}).items():
    Path(path).write_bytes(bytes(data))
if "-o" in args:
    Path(args[args.index("-o") + 1]).write_text(json.dumps(step["output"]))
for event in step.get("stream", []):
    print(json.dumps({{"session_id": "sess-1", **event}}), flush=True)
if step.get("hang"):
    import time
    time.sleep(step["hang"])
name = Path(sys.argv[0]).name
tokens = step.get("tokens", 100)
if name == "codex" and args[1] in ("resume", "fork"):  # like the real one: the whole session
    tokens = sum(s.get("tokens", 100) for s in steps[: len(calls) + 1])
if name == "claude":
    print(json.dumps({{"result": step.get("message", "done"), "session_id": "sess-1",
                      "is_error": False, "total_cost_usd": step.get("cost", 0.01),
                      "usage": {{"input_tokens": tokens, "output_tokens": 10}},
                      "modelUsage": step.get("modelUsage", {{}}),
                      "structured_output": step.get("output")}}))
else:
    print(json.dumps({{"type": "thread.started", "thread_id": "th-1"}}))
    print(json.dumps({{"type": "item.completed",
                      "item": {{"type": "agent_message", "text": step.get("message", "done")}}}}))
    if step.get("rerouted"):
        print(json.dumps({{"type": "item.completed", "item": {{"type": "error",
                          "message": "model rerouted: " + step["rerouted"] + " (HighRisk)"}}}}))
    print(json.dumps({{"type": "turn.completed",
                      "usage": {{"input_tokens": tokens, "output_tokens": 10,
                                **step.get("usage", {{}})}}}}))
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
    trust.grant(scan(shop_git))  # the Makefile added check commands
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


def worktree_of(repo: Path) -> str:
    """The worktree the next run will use, so scripted steps can write into it."""
    with store.connect() as conn:
        next_id = (conn.execute("SELECT COALESCE(MAX(id), 0) FROM runs").fetchone()[0]) + 1
    return str(loop.worktree_root() / f"{repo.name}-{next_id}")
