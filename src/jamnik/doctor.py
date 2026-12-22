"""`jamnik doctor`: check what JAMNIK's commands rely on, before a run finds out. No model calls.

Each finding says what is wrong and the command that fixes it. Problems that only weaken a
feature are warnings; a problem that stops JAMNIK from working at all is a failure.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from jamnik import capabilities, failures, guard, loop, memory, refs, rules, sandbox, store, trust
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


def _agent_finding(cap: capabilities.Capability) -> Finding:
    """One agent CLI, when at least one is installed. Nobody needs both, so an absent one is a
    fact and not a problem."""
    name = f"{cap.name} CLI"
    if not cap.installed:
        return Finding(name, Level.OK, "not installed; needed only to run tasks with it")
    version = cap.version or "version unknown"
    if cap.missing:
        return Finding(
            name,
            Level.WARN,
            f"{version} does not list {', '.join(cap.missing)}, which JAMNIK passes; "
            "runs with it will likely fail",
            f"update the {cap.name} CLI, or JAMNIK if the CLI is newer",
        )
    if cap.signed_in is False:
        return Finding(
            name, Level.WARN, f"{version}, not signed in", failures.login_command(cap.name)
        )
    how = f", signed in with {cap.sign_in}" if cap.sign_in else ""
    return Finding(name, Level.OK, version + how)


def _stale_knowledge(repo: Repo) -> list[Finding]:
    """Agent instructions and remembered facts that name what the repository no longer has:
    agents would act on them as if they were true."""
    out: list[Finding] = []
    seen: set[Path] = set()
    for doc, text in repo.agent_docs.items():
        real = (repo.root / doc).resolve()
        if real in seen:  # CLAUDE.md is often a symlink to AGENTS.md
            continue
        seen.add(real)
        gone = [r for r in refs.mentioned(text, symbols=False) if not refs.exists(repo, r)]
        if gone:
            out.append(
                Finding(
                    "agent instructions",
                    Level.WARN,
                    f"{doc} names {', '.join(refs.describe(r) for r in gone[:4])}, which the "
                    "repository no longer has; agents read this file as current",
                    f"update {doc}",
                )
            )
    stale = [
        (m, why)
        for m in memory.listing(repo)
        if m.status is memory.MemoryStatus.CONFIRMED and (why := memory.staleness(repo, m))
    ]
    if stale:
        first, why = stale[0]
        out.append(
            Finding(
                "memory",
                Level.WARN,
                (
                    "1 remembered fact is"
                    if len(stale) == 1
                    else f"{len(stale)} remembered facts are"
                )
                + f" stale and kept from agents, e.g. #{first.id}: {why}",
                "jamnik memory   (then `repin <id>` if still true, or `forget <id>`)",
            )
        )
    return out


def _rules_finding(repo: Repo) -> Finding:
    name = "project rules"
    try:
        r = rules.load(trust.origin(repo.root))
    except rules.RulesError as e:
        return Finding(
            name, Level.WARN, f"{e}; runs end undecided until it is fixed", f"edit {rules.FILE}"
        )
    parts = [
        f"{len(r.protected)} protected" if r.protected else "",
        f"{len(r.approve)} need approval" if r.approve else "",
        f"{len(r.boundaries)} boundaries" if r.boundaries else "",
        f"gates {', '.join(r.gates)}" if r.gates else "",
        "size limits" if r.max_files is not None or r.max_lines is not None else "",
        "existing tests must stay" if r.tests_intact else "",
    ]
    source = (
        rules.FILE
        if (trust.origin(repo.root) / rules.FILE).is_file()
        else f"defaults (no {rules.FILE})"
    )
    return Finding(name, Level.OK, f"{source}: " + ", ".join(p for p in parts if p))


def _reach_finding(agent: str) -> Finding:
    """What a session of this agent can read here, from a real test where the CLI allows one."""
    found = guard.reach(agent)
    return Finding(
        f"{agent} reach",
        Level.OK if found.protection is not guard.Protection.NONE else Level.WARN,
        found.says,
        ""
        if found.protection is not guard.Protection.NONE
        else f"unset {guard.MODE_ENV}"
        if not guard.required()
        else f"update the {agent} CLI",
    )


def _sandbox_finding() -> Finding:
    name = "check sandbox"
    try:
        current = sandbox.mode()
    except ValueError as e:
        return Finding(name, Level.WARN, str(e), f"unset {sandbox.MODE_ENV}")
    if sandbox.kind() == sandbox.SEATBELT:
        return Finding(name, Level.OK, sandbox.describe(sandbox.SEATBELT))
    detail = f"{sandbox.describe(sandbox.NONE)} ({sandbox.why_unconfined()})"
    if current == "require":
        return Finding(
            name,
            Level.FAIL,
            f"no sandbox here ({sandbox.why_unconfined()}), and {sandbox.MODE_ENV}=require "
            "refuses every check",
            f"run on macOS, or unset {sandbox.MODE_ENV} to accept unconfined checks",
        )
    if current == "off":
        return Finding(name, Level.WARN, detail, f"unset {sandbox.MODE_ENV}")
    return Finding(
        name,
        Level.WARN,
        detail,
        f"trust only repositories you would build by hand; {sandbox.MODE_ENV}=require refuses "
        "unconfined checks",
    )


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


def _command_finding() -> Finding | None:
    """Whether the fixes doctor prints can be typed: they start with `jamnik`. The desktop app's
    bundled Core ships a launcher next to its interpreter but cannot put it on PATH itself."""
    found = shutil.which("jamnik")
    if found:
        return Finding("jamnik command", Level.OK, tildify(Path(found)))
    launcher = Path(sys.executable).parent / "jamnik"
    if not launcher.is_file():
        return None
    return Finding(
        "jamnik command",
        Level.WARN,
        "not on PATH: the fixes above that start with `jamnik` need it in a terminal",
        f"mkdir -p ~/.local/bin && ln -sf {shlex.quote(str(launcher))} ~/.local/bin/jamnik"
        "   (and add ~/.local/bin to PATH if it is not there)",
    )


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

    agents = {cli: capabilities.probe(cli) for cli in ("claude", "codex")}
    if not any(a.installed for a in agents.values()):
        found.append(
            Finding(
                "agent CLIs",
                Level.FAIL,
                "neither claude nor codex is on PATH",
                "install the Claude Code or Codex CLI and sign in",
            )
        )
    else:
        found += [_agent_finding(a) for a in agents.values()]
        found += [_reach_finding(a.name) for a in agents.values() if a.installed]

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

    found.append(_sandbox_finding())
    found.append(_rules_finding(repo))
    found += _stale_knowledge(repo)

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

    # The hook is an extra for people who type into Claude Code itself.
    if hook := _hook_installed(repo):
        found.append(Finding("Claude Code hook", Level.OK, f"installed in {hook}"))
    elif agents["claude"].installed:
        detail = "not installed; `jamnik install` compiles prompts typed in Claude Code"
        found.append(Finding("Claude Code hook", Level.OK, detail))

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
    command = _command_finding()
    if command and any(f.fix.startswith("jamnik ") for f in found):
        found.append(command)
    return found
