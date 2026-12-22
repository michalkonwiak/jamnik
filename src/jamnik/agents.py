"""Coding agents run headless: start a session in a directory, then resume it with feedback.

Unlike `backends`, which make tool-free JSON calls to compile a spec, these sessions edit
files. Each turn returns the agent's last message, token usage, and the session id that a
later `resume` continues, so a fix round reuses the context the agent already built.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from jamnik import trust
from jamnik.backends import Usage, claude_usage, read_codex_turn
from jamnik.providers import launch

AGENT_TIMEOUT_S = 1800

# Claude Code deny rules: the agent may not edit the files that configure agents or git. A hook
# written there would run outside the agent's permission checks on the next turn. Deny rules
# apply to every built-in edit tool (Claude Code permissions docs). `trust.require` refuses the
# next turn anyway if one of these files changed, which also covers Codex.
PROTECTED_EDITS = tuple(
    f"Edit(./{path})" for path in (".mcp.json", ".claude/**", ".codex/**", ".git/**")
)


@dataclass(frozen=True)
class Turn:
    message: str
    session: str | None
    usage: Usage
    error: str | None = None
    # The usage covers the whole session so far, not this turn alone.
    session_usage: bool = False


class Agent(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str | None: ...

    @property
    def effort(self) -> str | None: ...

    def start(self, prompt: str, cwd: str, allowed: tuple[str, ...]) -> Turn: ...

    def resume(self, session: str, prompt: str, cwd: str, allowed: tuple[str, ...]) -> Turn: ...


def _call(cmd: list[str], stdin: str, cwd: str) -> tuple[subprocess.CompletedProcess[str], float]:
    """One agent turn in a workspace. The repository it came from must be trusted, and the
    workspace must not carry agent configuration the trusted repository lacks."""
    try:
        trust.require(Path(cwd))
    except trust.Untrusted as e:
        return subprocess.CompletedProcess(cmd, 126, "", str(e)), 0.0
    start = time.monotonic()
    out = launch(cmd, stdin, cwd, AGENT_TIMEOUT_S)
    return out, time.monotonic() - start


@dataclass(frozen=True)
class CodexAgent:
    """`codex exec` with a workspace-write sandbox and no approval prompts. The session is
    persisted (no `--ephemeral`) so `codex exec resume` can continue it."""

    model: str | None = None
    user_tools: bool = False
    effort: str | None = None
    name: str = "codex"

    def _flags(self) -> list[str]:
        isolation = [] if self.user_tools else ["--ignore-user-config"]
        flags = ["--json", *isolation, "-c", 'approval_policy="never"']
        if self.effort:
            flags += ["-c", f"model_reasoning_effort={json.dumps(self.effort)}"]
        return flags + (["--model", self.model] if self.model else [])

    def start(self, prompt: str, cwd: str, allowed: tuple[str, ...]) -> Turn:
        cmd = ["codex", "exec", *self._flags(), "--sandbox", "workspace-write", "-"]
        return self._turn(*_call(cmd, prompt, cwd))

    def resume(self, session: str, prompt: str, cwd: str, allowed: tuple[str, ...]) -> Turn:
        # `exec resume` has no --sandbox flag; the config key sets the same mode.
        cmd = ["codex", "exec", "resume", *self._flags(), "-c", 'sandbox_mode="workspace-write"']
        return self._turn(*_call([*cmd, session, "-"], prompt, cwd), session)

    @staticmethod
    def _turn(
        out: subprocess.CompletedProcess[str], seconds: float, session: str | None = None
    ) -> Turn:
        turn = read_codex_turn(out.stdout, seconds)
        error = turn.error
        if out.returncode and not error:
            error = (out.stderr or out.stdout).strip()[-800:] or f"exit {out.returncode}"
        return Turn(
            message=turn.message,
            session=turn.thread_id or session,
            usage=turn.usage or Usage(seconds=seconds),
            error=error,
        )


@dataclass(frozen=True)
class ClaudeAgent:
    """`claude -p` that may edit files and run only the repository's own check commands."""

    model: str | None = None
    user_tools: bool = False
    effort: str | None = None
    name: str = "claude"

    def _cmd(self, allowed: tuple[str, ...]) -> list[str]:
        cmd = ["claude", "-p", "--output-format", "json", "--permission-mode", "acceptEdits"]
        if not self.user_tools:
            # The user's MCP servers and skills add their definitions to every turn of a task
            # that needs only file tools and the repository's checks. The project's CLAUDE.md
            # still loads.
            cmd += ["--strict-mcp-config", "--disable-slash-commands"]
        tools = ["Read", "Edit", "Write", "Glob", "Grep"] + [f"Bash({c}:*)" for c in allowed]
        cmd += ["--allowedTools", *tools, "--disallowedTools", *PROTECTED_EDITS]
        cmd += ["--effort", self.effort] if self.effort else []
        return cmd + (["--model", self.model] if self.model else [])

    def start(self, prompt: str, cwd: str, allowed: tuple[str, ...]) -> Turn:
        return self._turn(*_call(self._cmd(allowed), prompt, cwd))

    def resume(self, session: str, prompt: str, cwd: str, allowed: tuple[str, ...]) -> Turn:
        return self._turn(*_call([*self._cmd(allowed), "--resume", session], prompt, cwd), session)

    @staticmethod
    def _turn(
        out: subprocess.CompletedProcess[str], seconds: float, session: str | None = None
    ) -> Turn:
        try:
            env: dict[str, Any] = json.loads(out.stdout)
        except json.JSONDecodeError:
            env = {}
        usage, session_usage = claude_usage(env, seconds)
        error = None
        if out.returncode or env.get("is_error") or not env:
            error = str(env.get("result") or out.stderr or out.stdout).strip()[-800:] or "failed"
        return Turn(
            message=str(env.get("result") or ""),
            session=env.get("session_id") or session,
            usage=usage,
            error=error,
            session_usage=session_usage,
        )


AGENTS: dict[str, type[CodexAgent] | type[ClaudeAgent]] = {
    "codex": CodexAgent,
    "claude": ClaudeAgent,
}


def make_agent(
    name: str, model: str | None = None, user_tools: bool = False, effort: str | None = None
) -> Agent:
    """An agent CLI isolated from the user's own MCP servers, skills, and Codex config, unless
    `user_tools` asks for them."""
    if name not in AGENTS:
        raise ValueError(f"agent must be one of {', '.join(AGENTS)}, not {name!r}")
    return AGENTS[name](model=model, user_tools=user_tools, effort=effort)


def command_prefixes(commands: list[str]) -> tuple[str, ...]:
    """Check commands as shell-free prefixes an agent may run (`uv run pytest`)."""
    return tuple(dict.fromkeys(shlex.join(shlex.split(c)) for c in commands))
