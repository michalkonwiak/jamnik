"""`jamnik doctor`: check what JAMNIK's commands rely on, before a run finds out. No model calls.

Each finding says what is wrong and the command that fixes it. Problems that only weaken a
feature are warnings; a problem that stops JAMNIK from working at all is a failure.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from jamnik import loop, store, trust
from jamnik.repo import Repo


class Level(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class Finding:
    name: str
    level: Level
    detail: str
    fix: str = ""


def _version(cli: str) -> str | None:
    if not shutil.which(cli):
        return None
    try:
        out = subprocess.run(
            [cli, "--version"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return "installed, version unknown"
    return (out.stdout or out.stderr).strip().splitlines()[0] if out.returncode == 0 else None


def _hook_installed(repo: Repo) -> Path | None:
    for base in (repo.root, Path.home()):
        path = base / ".claude" / "settings.json"
        try:
            groups = json.loads(path.read_text()).get("hooks", {}).get("UserPromptSubmit", [])
        except (OSError, ValueError, AttributeError):
            continue
        commands = [str(h.get("command", "")) for g in groups for h in g.get("hooks", [])]
        if any(c.endswith("jamnik hook") for c in commands):
            return path
    return None


def tildify(path: Path) -> str:
    """A path for display, with the home directory as `~`."""
    home = Path.home()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def checks(repo: Repo) -> list[Finding]:
    found: list[Finding] = []
    home = store.db_path().parent
    try:
        home.mkdir(parents=True, exist_ok=True)
        writable = os.access(home, os.W_OK)
    except OSError:
        writable = False
    found.append(
        Finding("JAMNIK home", Level.OK, tildify(home))
        if writable
        else Finding(
            "JAMNIK home",
            Level.FAIL,
            f"{tildify(home)} is not writable",
            "set JAMNIK_HOME to a writable directory",
        )
    )

    if not repo.is_git or not repo.git("rev-parse", "HEAD"):
        found.append(
            Finding(
                "git",
                Level.WARN,
                "not a git repository with a commit: headless runs and verify need one",
                "git init && git add -A && git commit -m 'Initial commit'",
            )
        )
    elif not repo.git("config", "user.email"):
        found.append(
            Finding(
                "git identity",
                Level.WARN,
                "no git user.email: a headless run leaves its work staged instead of committed",
                'git config --global user.email "you@example.com"',
            )
        )
    else:
        found.append(Finding("git", Level.OK, f"identity {repo.git('config', 'user.email')}"))

    agents = {cli: _version(cli) for cli in ("claude", "codex")}
    if not any(agents.values()):
        found.append(
            Finding(
                "agent CLIs",
                Level.FAIL,
                "neither claude nor codex is on PATH",
                "install the Claude Code or Codex CLI and sign in",
            )
        )
    for cli, version in agents.items() if any(agents.values()) else ():
        found.append(
            Finding(f"{cli} CLI", Level.OK, version)
            if version
            else Finding(
                f"{cli} CLI",
                Level.WARN,
                f"not on PATH: `jamnik run -a {cli}` and `-b {cli}` will not work",
                f"install the {cli} CLI and sign in",
            )
        )

    workspace = trust.status(repo)
    found.append(
        Finding("workspace trust", Level.OK, "trusted: checks and agent runs may execute here")
        if workspace.level is trust.TrustLevel.TRUSTED
        else Finding(
            "workspace trust",
            Level.WARN,
            "; ".join(workspace.changes)
            if workspace.changes
            else "not trusted: JAMNIK compiles here but runs no check and no agent",
            "jamnik trust   (shows what it allows, then asks)",
        )
    )

    commands = {
        r: c.command for r in ("test", "lint", "typecheck", "check") if (c := repo.command(r))
    }
    found.append(
        Finding("checks", Level.OK, ", ".join(f"{r}: `{c}`" for r, c in commands.items()))
        if "test" in commands
        else Finding(
            "checks",
            Level.WARN,
            f"no test command found: verify can only run {', '.join(commands) or 'nothing'}",
            "add a `test` script (Makefile, package.json, pyproject) or document it in AGENTS.md",
        )
    )

    hook = _hook_installed(repo)
    found.append(
        Finding("Claude Code hook", Level.OK, f"installed in {hook}")
        if hook
        else Finding(
            "Claude Code hook",
            Level.WARN,
            "not installed: prompts in Claude Code are not compiled",
            "jamnik install  (or jamnik install --user)",
        )
    )

    states = [loop.RunState.model_validate_json(r) for r in store.runs(repo.root, 50)]
    interrupted = [
        s.id for s in states if s.status is loop.Status.RUNNING and loop.holder(s.id) is None
    ]
    waiting = [s.id for s in states if s.phase is loop.Phase.DONE and not s.closed]
    if interrupted:
        found.append(
            Finding(
                "interrupted runs",
                Level.WARN,
                ", ".join(f"#{i}" for i in interrupted),
                f"jamnik run --resume {interrupted[0]}  (or jamnik runs drop {interrupted[0]})",
            )
        )
    if waiting:
        found.append(
            Finding(
                "finished runs",
                Level.WARN,
                f"{', '.join(f'#{i}' for i in waiting)} kept {'its' if len(waiting) == 1 else 'their'} worktree",
                f"jamnik runs show {waiting[0]}, then jamnik runs take|drop {waiting[0]}",
            )
        )
    return found
