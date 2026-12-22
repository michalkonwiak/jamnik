"""What the user and the project already give their agents: skills, instructions, MCP servers.

JAMNIK does not have its own kind of any of them. It lists what the agent CLIs load by
themselves, so the app can offer a skill by name and say what an agent will not get, and why.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import Field

from jamnik.config import ProviderName
from jamnik.guard import skill_folders
from jamnik.ir import Model
from jamnik.providers import launch

TIMEOUT_S = 15
HEAD_CHARS = 4000
INSTRUCTIONS: dict[str, tuple[ProviderName, ...]] = {
    "AGENTS.md": ("codex",),
    "CLAUDE.md": ("claude",),
}


class Skill(Model):
    name: str
    description: str
    scope: Literal["project", "user"]
    agents: list[ProviderName] = Field(description="Whose CLI finds it by itself")
    path: str


class McpServer(Model):
    name: str
    enabled: bool


class Extensions(Model):
    skills: list[Skill]
    instructions: dict[str, list[ProviderName]] = Field(description="Files in the project's root")
    mcp: list[McpServer] | None = Field(
        description="Codex's own servers, by name; null: Codex could not say"
    )


def _head(path: Path) -> dict[str, str]:
    """`name` and `description` of a SKILL.md, whose front matter is a few plain YAML lines."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:HEAD_CHARS]
    except OSError:
        return {}
    found = re.match(r"---\s*\n(.*?)\n---", text, re.S)
    if not found:
        return {}
    fields: dict[str, str] = {}
    key = ""
    for line in found.group(1).splitlines():
        if top := re.match(r"([\w-]+):\s*(.*)$", line):
            key = top[1]
            fields[key] = top[2].strip().strip("\"'").removeprefix(">-").removeprefix(">").strip()
        elif key and line[:1].isspace():
            fields[key] = f"{fields[key]} {line.strip()}".strip()
    return fields


def _in(
    folder: Path, scope: Literal["project", "user"], agents: list[ProviderName]
) -> Iterator[Skill]:
    if not os.access(folder, os.R_OK | os.X_OK):
        return
    for at in sorted(folder.glob("*/SKILL.md")):
        head = _head(at)
        name = head.get("name") or at.parent.name
        yield Skill(
            name=name,
            description=head.get("description", "")[:300],
            scope=scope,
            agents=agents,
            path=str(at),
        )


def skills(root: Path) -> list[Skill]:
    """The project's first. One that both CLIs have under the same name is listed once."""
    home = Path.home()
    codex, claude = cast(list[ProviderName], ["codex"]), cast(list[ProviderName], ["claude"])
    found = [
        *_in(root / ".agents/skills", "project", codex),
        *_in(root / ".claude/skills", "project", claude),
        *(s for folder in skill_folders(home) for s in _in(folder, "user", codex)),
        *_in(home / ".claude/skills", "user", claude),
    ]
    listed: dict[tuple[str, str], Skill] = {}
    for skill in found:
        same = listed.get((skill.scope, skill.name))
        both = sorted({*skill.agents, *(same.agents if same else [])})
        listed[skill.scope, skill.name] = (same or skill).model_copy(update={"agents": both})
    return list(listed.values())


def _codex_servers() -> list[McpServer] | None:
    if not shutil.which("codex"):
        return None
    out = launch(["codex", "mcp", "list", "--json"], "", str(Path.home()), TIMEOUT_S)
    try:
        listed = cast(object, json.loads(out.stdout)) if out.returncode == 0 else None
    except json.JSONDecodeError:
        return None
    if not isinstance(listed, list):
        return None
    # The rest of an entry can hold tokens, so nothing but the name leaves this function.
    servers = [cast(dict[str, Any], s) for s in cast(list[object], listed) if isinstance(s, dict)]
    return [
        McpServer(name=str(s["name"]), enabled=s.get("enabled") is not False)
        for s in servers
        if s.get("name")
    ]


def found(root: Path) -> Extensions:
    return Extensions(
        skills=skills(root),
        instructions={n: list(a) for n, a in INSTRUCTIONS.items() if (root / n).is_file()},
        mcp=_codex_servers(),
    )
