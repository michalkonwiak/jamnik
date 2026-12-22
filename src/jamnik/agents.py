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
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from jamnik import guard, trust
from jamnik.backends import (
    ClaudeStream,
    CodexStream,
    LimitName,
    Live,
    Source,
    Step,
    Usage,
)
from jamnik.providers import launch

AGENT_TIMEOUT_S = 1800

# Claude Code deny rules: the agent may not edit the files that configure agents or git. A hook
# written there would run outside the agent's permission checks on the next turn. Deny rules
# apply to every built-in edit tool (Claude Code permissions docs). `trust.require` refuses the
# next turn anyway if one of these files changed, which also covers Codex.
PROTECTED_EDITS = tuple(
    f"Edit(./{path})" for path in (".mcp.json", ".claude/**", ".codex/**", ".git/**")
)


READ_TOOLS = ("Read", "Glob", "Grep")
EDIT_TOOLS = ("Edit", "Write")


@dataclass(frozen=True)
class Limit:
    """What one turn may spend, and who hears about it while it does. Claude Code reports each
    model call, so its turns stop mid-way at `tokens`. Codex reports a turn's tokens only when the
    turn ends, so there the limit holds between turns."""

    tokens: int | None = None
    usd: float | None = None
    # The largest conversation. Claude Code is stopped at it; Codex shortens its own.
    context: int | None = None
    progress: Callable[[Live], None] | None = None


NO_LIMIT = Limit()


@dataclass(frozen=True)
class Turn:
    message: str
    session: str | None
    usage: Usage
    error: str | None = None
    # The usage covers the whole session so far, not this turn alone.
    session_usage: bool = False
    steps: list[Step] = field(default_factory=list[Step])
    # Which limit ended the turn, with whatever `message` it had by then.
    stopped: LimitName | None = None
    # What the agent read, ran, and wrote, in order.
    actions: list[Source] = field(default_factory=list[Source])


class Agent(Protocol):
    @property
    def can_fork(self) -> bool:
        """Whether a session can go on in another directory, with other permissions."""
        ...

    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str | None: ...

    @property
    def effort(self) -> str | None: ...

    def showing(self, images: tuple[str, ...]) -> Agent:
        """The same agent, with these pictures beside the next message."""
        ...

    def start(
        self, prompt: str, cwd: str, allowed: tuple[str, ...], limit: Limit = NO_LIMIT
    ) -> Turn: ...

    def resume(
        self,
        session: str,
        prompt: str,
        cwd: str,
        allowed: tuple[str, ...],
        limit: Limit = NO_LIMIT,
    ) -> Turn: ...

    def fork(
        self,
        session: str,
        prompt: str,
        cwd: str,
        allowed: tuple[str, ...],
        limit: Limit = NO_LIMIT,
    ) -> Turn:
        """Only when `can_fork`."""
        ...


def _call(
    cmd: list[str],
    stdin: str,
    cwd: str,
    watch: Callable[[str], bool] | None = None,
    user_tools: bool = False,
) -> tuple[subprocess.CompletedProcess[str], float]:
    """One agent turn in a workspace. The repository it came from must be trusted, and the
    workspace must not carry agent configuration the trusted repository lacks."""
    try:
        trust.require(Path(cwd))
        guard.ensure(cmd[0], user_tools)
    except (trust.Untrusted, guard.Unprotected) as e:
        return subprocess.CompletedProcess(cmd, 126, "", str(e)), 0.0
    start = time.monotonic()
    out = launch(cmd, stdin, cwd, AGENT_TIMEOUT_S, watch)
    return out, time.monotonic() - start


@dataclass(frozen=True)
class CodexAgent:
    """`codex exec` in its own sandbox, workspace-write or read-only, and no approval prompts. The
    session is persisted (no `--ephemeral`) so `codex exec resume` can continue it."""

    model: str | None = None
    user_tools: bool = False
    effort: str | None = None
    read_only: bool = False
    name: str = "codex"
    can_fork: bool = True
    sees_images: bool = True
    images: tuple[str, ...] = ()

    def showing(self, images: tuple[str, ...]) -> CodexAgent:
        return replace(self, images=images)

    def _confined(self, cwd: str, resumed: bool = False) -> list[str]:
        return guard.codex_confined(Path(cwd), not self.read_only, resumed)

    def _flags(self) -> list[str]:
        isolation = [] if self.user_tools else ["--ignore-user-config"]
        flags = ["--json", *isolation, "-c", 'approval_policy="never"']
        if self.read_only:  # a question may be about a folder without git; JAMNIK checked trust
            flags.append("--skip-git-repo-check")
        if self.effort:
            flags += ["-c", f"model_reasoning_effort={json.dumps(self.effort)}"]
        # With `=`, or the option would take the arguments after it for pictures too.
        flags += [f"--image={path}" for path in self.images]
        return flags + (["--model", self.model] if self.model else [])

    def _exec(self, cwd: str) -> list[str]:
        cmd = ["codex", "exec", *self._flags(), *self._confined(cwd)]
        if not self.user_tools:
            # Agents an agent starts spend tokens nobody approved, and their tool definitions are
            # part of every model call. A resumed or forked session keeps the choice.
            cmd.append("--no-subagents")
        return [*cmd, "-"]

    @staticmethod
    def _context(limit: Limit) -> list[str]:
        if limit.context is None:
            return []
        return ["-c", f"model_auto_compact_token_limit={limit.context}"]

    def start(
        self, prompt: str, cwd: str, allowed: tuple[str, ...], limit: Limit = NO_LIMIT
    ) -> Turn:
        cmd = self._exec(cwd)
        return self._run([*cmd[:-1], *self._context(limit), "-"], prompt, cwd, limit)

    def fork(
        self,
        session: str,
        prompt: str,
        cwd: str,
        allowed: tuple[str, ...],
        limit: Limit = NO_LIMIT,
    ) -> Turn:
        """A new session that starts with everything `session` holds, in `cwd` and with this
        agent's own permissions. The original stays as it was."""
        return self._run(self._continue("fork", session, cwd, limit), prompt, cwd, limit)

    def _continue(self, how: str, session: str, cwd: str, limit: Limit) -> list[str]:
        flags = [*self._flags(), *self._confined(cwd, True), *self._context(limit)]
        return ["codex", "exec", how, *flags, session, "-"]

    def resume(
        self,
        session: str,
        prompt: str,
        cwd: str,
        allowed: tuple[str, ...],
        limit: Limit = NO_LIMIT,
    ) -> Turn:
        cmd = self._continue("resume", session, cwd, limit)
        return self._run(cmd, prompt, cwd, limit, session)

    def _run(
        self, cmd: list[str], prompt: str, cwd: str, limit: Limit, session: str | None = None
    ) -> Turn:
        stream = CodexStream(cwd, limit.progress)
        out, seconds = _call(cmd, prompt, cwd, stream.feed, self.user_tools)
        usage = stream.usage(seconds)
        error = stream.error
        if out.returncode and not error:
            error = (out.stderr or out.stdout).strip()[-800:] or f"exit {out.returncode}"
        return Turn(
            message=stream.message,
            session=stream.session or session,
            usage=usage or Usage(seconds=seconds),
            error=error,
            # Codex counts a thread from its start, forked and resumed turns included.
            session_usage=usage is not None,
            actions=stream.actions,
        )


@dataclass(frozen=True)
class ClaudeAgent:
    """`claude -p` that may edit files and run only the repository's own check commands, or, when
    `read_only`, change nothing and run what Claude Code itself counts as reading."""

    model: str | None = None
    user_tools: bool = False
    effort: str | None = None
    read_only: bool = False
    name: str = "claude"
    # `--fork-session` exists, but whether it finds a session from another directory is not known.
    can_fork: bool = False
    # Its headless mode takes pictures only as structured input, which JAMNIK does not use yet.
    sees_images: bool = False

    def showing(self, images: tuple[str, ...]) -> ClaudeAgent:
        raise NotImplementedError("pictures are not checked with Claude Code yet")

    def _open(self) -> tuple[str, ...]:
        """What needs no permission. Glob and Grep follow the Read rules, Write the Edit rules."""
        if not guard.required():
            return READ_TOOLS if self.read_only else (*READ_TOOLS, *EDIT_TOOLS)
        return guard.CLAUDE_READS if self.read_only else (*guard.CLAUDE_READS, *guard.CLAUDE_EDITS)

    def _cmd(self, allowed: tuple[str, ...], limit: Limit = NO_LIMIT) -> list[str]:
        mode = "default" if self.read_only else "acceptEdits"
        tools = READ_TOOLS if self.read_only else (*READ_TOOLS, *EDIT_TOOLS)
        cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose"]
        cmd += ["--permission-mode", mode]
        if not self.user_tools:
            # The user's MCP servers and skills, and the built-in tools a headless task has no
            # use for, add their definitions to every model call. The built-in ones include
            # subagents, whose tokens nobody approved. The project's CLAUDE.md still loads.
            cmd += ["--strict-mcp-config", "--disable-slash-commands"]
            cmd += ["--tools", ",".join((*tools, "Bash"))]
        cmd += ["--allowedTools", *self._open(), *(f"Bash({c}:*)" for c in allowed)]
        cmd += ["--disallowedTools"]
        cmd += [*EDIT_TOOLS, "NotebookEdit"] if self.read_only else PROTECTED_EDITS
        cmd += guard.CLAUDE_DENIED if guard.required() else ()
        cmd += ["--effort", self.effort] if self.effort else []
        cmd += ["--max-budget-usd", f"{limit.usd:.4f}"] if limit.usd is not None else []
        return cmd + (["--model", self.model] if self.model else [])

    def start(
        self, prompt: str, cwd: str, allowed: tuple[str, ...], limit: Limit = NO_LIMIT
    ) -> Turn:
        return self._run(self._cmd(allowed, limit), prompt, cwd, limit)

    def resume(
        self,
        session: str,
        prompt: str,
        cwd: str,
        allowed: tuple[str, ...],
        limit: Limit = NO_LIMIT,
    ) -> Turn:
        cmd = [*self._cmd(allowed, limit), "--resume", session]
        return self._run(cmd, prompt, cwd, limit, session)

    def fork(
        self,
        session: str,
        prompt: str,
        cwd: str,
        allowed: tuple[str, ...],
        limit: Limit = NO_LIMIT,
    ) -> Turn:
        raise NotImplementedError

    @staticmethod
    def _run(
        cmd: list[str], prompt: str, cwd: str, limit: Limit, session: str | None = None
    ) -> Turn:
        stream = ClaudeStream(cwd, limit.tokens, limit.progress, limit.context)
        out, seconds = _call(cmd, prompt, cwd, stream.feed)
        usage, whole_session = stream.usage(seconds)
        end = stream.result
        spent: LimitName | None = "usd" if end.get("subtype") == "error_max_budget_usd" else None
        stopped = stream.stopped or spent
        error = None
        if not stopped and (out.returncode or end.get("is_error") or not end):
            error = str(end.get("result") or out.stderr or out.stdout[-800:]).strip()[-800:]
            error = error or "failed"
        return Turn(
            message=str(end.get("result") or stream.text),
            session=stream.session or session,
            usage=usage,
            error=error,
            session_usage=whole_session,
            steps=stream.steps,
            actions=stream.actions,
            stopped=stopped,
        )


AGENTS: dict[str, type[CodexAgent] | type[ClaudeAgent]] = {
    "codex": CodexAgent,
    "claude": ClaudeAgent,
}


def make_agent(
    name: str,
    model: str | None = None,
    user_tools: bool = False,
    effort: str | None = None,
    read_only: bool = False,
) -> Agent:
    """An agent CLI isolated from the user's own MCP servers, skills, and Codex config, unless
    `user_tools` asks for them."""
    if name not in AGENTS:
        raise ValueError(f"agent must be one of {', '.join(AGENTS)}, not {name!r}")
    return AGENTS[name](model=model, user_tools=user_tools, effort=effort, read_only=read_only)


def command_prefixes(commands: list[str]) -> tuple[str, ...]:
    """Check commands as shell-free prefixes an agent may run (`uv run pytest`)."""
    return tuple(dict.fromkeys(shlex.join(shlex.split(c)) for c in commands))
