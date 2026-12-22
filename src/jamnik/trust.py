"""Workspace trust: JAMNIK executes nothing from a repository the user has not trusted.

Reading a repository to compile a spec runs none of its code. Some operations do run its code:
the check commands that verification runs, and an agent session, which runs commands and, for
Claude Code, the hooks in the repository's `.claude/settings.json`. Those operations need trust.

Trust is a decision about specific things, so it records them:
- the check commands JAMNIK found, which are the only commands verification may run;
- a hash of the agent configuration files that can execute code or change what an agent may
  do (`AGENT_CONFIG`).

When a check command is added or an agent configuration file changes, for example after a
pull, the repository is `changed` and needs trust again. Verification inside a run's worktree
runs only commands trusted for the repository the run came from, so an agent cannot add a
command for JAMNIK to run outside the agent's sandbox. See ADR 0015 and docs/SECURITY-MODEL.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

from jamnik import store
from jamnik.ir import Model
from jamnik.repo import Repo, git_argv, scan

# Project paths through which an agent CLI may run code or gain permissions in a session:
# Claude Code settings, hooks, subagents, skills, and commands under `.claude/`; Codex config,
# hooks (`.codex/hooks.json`), and rules under `.codex/`; MCP servers in `.mcp.json`. The whole
# directories count, so a file type a CLI adds later is covered without a JAMNIK change.
# `jamnik.toml` holds the project rules JAMNIK enforces (rules.py): loosening them needs trust
# again, and an agent that edits them in its worktree stops its run.
AGENT_CONFIG = (".claude", ".codex", ".mcp.json", "jamnik.toml")


class TrustLevel(StrEnum):
    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"
    CHANGED = "changed"


class SurfaceKind(StrEnum):
    CHECK = "check"
    CLAUDE_HOOK = "claude_hook"
    CLAUDE_PERMISSIONS = "claude_permissions"
    MCP_SERVER = "mcp_server"
    CLAUDE_FILES = "claude_files"
    CODEX_CONFIG = "codex_config"
    INSTRUCTIONS = "instructions"


class Surface(Model):
    """Something in the repository that can run code or steer an agent."""

    kind: SurfaceKind
    source: str
    detail: str
    runs: bool  # whether a JAMNIK run executes or loads it


class Trust(Model):
    root: str
    level: TrustLevel
    owned: bool
    granted_at: float | None
    surfaces: list[Surface]
    changes: list[str]


class Untrusted(PermissionError):
    pass


SCHEMA = """
CREATE TABLE IF NOT EXISTS trust (
    root TEXT PRIMARY KEY,
    commands TEXT NOT NULL,
    config TEXT NOT NULL,
    at REAL NOT NULL
);
"""


def origin(root: Path) -> Path:
    """The repository a path belongs to: for a run's git worktree, the main checkout."""
    root = root.resolve()
    out = subprocess.run(
        git_argv("rev-parse", "--path-format=absolute", "--git-common-dir"),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    common = Path(out.stdout.strip()) if out.returncode == 0 else None
    if common is not None and common.name == ".git":
        return common.parent.resolve()
    return root


def config_files(root: Path) -> list[str]:
    """Every file and link under `AGENT_CONFIG`, relative to `root`, sorted. Links are listed,
    never followed."""
    found: list[str] = []
    for rel in AGENT_CONFIG:
        top = root / rel
        if top.is_symlink() or top.is_file():
            found.append(rel)
        elif top.is_dir():
            for dirpath, dirnames, filenames in os.walk(top):
                base = Path(dirpath)
                found += [
                    (base / n).relative_to(root).as_posix()
                    for n in filenames + [d for d in dirnames if (base / d).is_symlink()]
                ]
    return sorted(found)


def _config_hash(root: Path) -> str:
    h = hashlib.sha256()
    for rel in config_files(root):
        p = root / rel
        h.update(rel.encode() + b"\0")
        try:
            h.update(b"link:" + os.readlink(p).encode() if p.is_symlink() else p.read_bytes())
        except OSError:
            h.update(b"unreadable")
        h.update(b"\0")
    return h.hexdigest()


def _record(root: Path) -> tuple[list[str], str, float] | None:
    with store.connect() as conn:
        conn.executescript(SCHEMA)
        row = conn.execute(
            "SELECT commands, config, at FROM trust WHERE root = ?", (str(root),)
        ).fetchone()
    return (json.loads(row[0]), row[1], row[2]) if row else None


def _json(root: Path, rel: str) -> Any:
    try:
        return json.loads((root / rel).read_text())
    except (OSError, ValueError):
        return {}


def _items(value: Any) -> list[Any]:
    """A JSON list, or nothing: repository files are untrusted input of any shape."""
    return list(cast(list[Any], value)) if isinstance(value, list) else []


def _keys(value: Any) -> list[str]:
    return [str(k) for k in cast(dict[str, Any], value)] if isinstance(value, dict) else []


def _field(value: Any, key: str) -> Any:
    return cast(dict[str, Any], value).get(key) if isinstance(value, dict) else None


def _hooks(settings: Any) -> list[str]:
    """`Event: command` for each hook in a Claude Code settings file."""
    found: list[str] = []
    hooks = _field(settings, "hooks")
    for event in _keys(hooks):
        for entry in _items(_field(hooks, event)):
            for hook in _items(_field(entry, "hooks")):
                found.append(f"{event}: {_field(hook, 'command') or hook}")
    return found


def inventory(repo: Repo) -> list[Surface]:
    """What in this repository can run code or steer an agent, and whether JAMNIK runs it."""
    root = repo.root
    found = [
        Surface(kind=SurfaceKind.CHECK, source=c.source, detail=c.command, runs=True)
        for c in repo.commands
    ]
    for rel in (".claude/settings.json", ".claude/settings.local.json"):
        settings = _json(root, rel)
        found += [
            Surface(kind=SurfaceKind.CLAUDE_HOOK, source=rel, detail=hook, runs=True)
            for hook in _hooks(settings)
        ]
        allow = _items(_field(_field(settings, "permissions"), "allow"))
        if allow:
            found.append(
                Surface(
                    kind=SurfaceKind.CLAUDE_PERMISSIONS,
                    source=rel,
                    detail="allows " + ", ".join(map(str, allow[:6])),
                    runs=True,
                )
            )
    servers = _field(_json(root, ".mcp.json"), "mcpServers")
    for name in _keys(servers):
        found.append(
            Surface(kind=SurfaceKind.MCP_SERVER, source=".mcp.json", detail=name, runs=False)
        )
    known = {".claude/settings.json", ".claude/settings.local.json", ".mcp.json"}
    groups: dict[str, int] = {}
    for rel in config_files(root):
        if rel not in known:
            group = "/".join(rel.split("/")[:2])
            groups[group] = groups.get(group, 0) + 1
    for group, count in groups.items():
        codex = group.startswith(".codex")
        found.append(
            Surface(
                kind=SurfaceKind.CODEX_CONFIG if codex else SurfaceKind.CLAUDE_FILES,
                source=group,
                detail=f"{count} file{'s' if count > 1 else ''}",
                runs=not codex,
            )
        )
    for name in sorted(repo.agent_docs):
        found.append(
            Surface(
                kind=SurfaceKind.INSTRUCTIONS, source=name, detail="agent instructions", runs=True
            )
        )
    return found


def _owned(root: Path) -> bool:
    return root.stat().st_uid == os.getuid()


def status(repo: Repo) -> Trust:
    root = origin(repo.root)
    base = repo if root == repo.root.resolve() else scan(root)
    record = _record(root)
    changes: list[str] = []
    if record is None:
        level = TrustLevel.UNTRUSTED
    else:
        commands, config, _ = record
        added = [c.command for c in base.commands if c.command not in commands]
        changes += [f"new check command: {c}" for c in added]
        if config != _config_hash(root):
            changes.append("agent configuration changed under " + ", ".join(AGENT_CONFIG))
        level = TrustLevel.CHANGED if changes else TrustLevel.TRUSTED
    return Trust(
        root=str(root),
        level=level,
        owned=_owned(root),
        granted_at=record[2] if record else None,
        surfaces=inventory(base),
        changes=changes,
    )


def grant(repo: Repo) -> Trust:
    """Trust a repository as it is now: its check commands and agent configuration."""
    root = origin(repo.root)
    base = repo if root == repo.root.resolve() else scan(root)
    if not _owned(root):
        raise Untrusted(
            f"workspace trust: {root} belongs to another user; JAMNIK trusts only your own repositories"
        )
    commands = json.dumps(sorted(c.command for c in base.commands))
    with store.connect() as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT OR REPLACE INTO trust (root, commands, config, at) VALUES (?, ?, ?, ?)",
            (str(root), commands, _config_hash(root), time.time()),
        )
    return status(base)


def revoke(repo: Repo) -> Trust:
    root = origin(repo.root)
    with store.connect() as conn:
        conn.executescript(SCHEMA)
        conn.execute("DELETE FROM trust WHERE root = ?", (str(root),))
    return status(repo)


def require(path: Path, command: str | None = None) -> None:
    """Refuse unless the repository at `path` (or the one its worktree came from) is trusted,
    its agent configuration is unchanged, and `command`, if given, is a trusted check command.
    Called right before JAMNIK executes anything in a repository."""
    root = origin(path)
    record = _record(root)
    hint = f"run `jamnik trust` in {root} after reviewing what it allows"
    if record is None:
        raise Untrusted(f"workspace trust: {root} is not trusted; {hint}")
    commands, config, _ = record
    if config != _config_hash(root):
        raise Untrusted(
            f"workspace trust: the agent configuration in {root} changed since it was trusted; {hint}"
        )
    here = path.resolve()
    if here != root and config != _config_hash(here):
        # An agent wrote hooks, MCP servers, or permissions into its own worktree. The next
        # turn would load them outside the agent's permission checks.
        raise Untrusted(
            f"workspace trust: the agent configuration in {here} differs from the trusted one in {root}; "
            "JAMNIK does not run an agent or a check with configuration the agent wrote"
        )
    if command is not None and command not in commands:
        raise Untrusted(
            f"workspace trust: `{command}` is not a trusted check command of {root}; {hint}"
        )
