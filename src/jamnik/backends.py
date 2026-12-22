"""LLM backends. Each one runs a coding-agent CLI the user is already signed in to, so
JAMNIK needs no API keys and no provider SDK.

`providers.INNER_ENV` marks child processes so JAMNIK's own prompt hook does not recurse.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from jamnik.providers import launch

TIMEOUT_S = 300


class BackendError(RuntimeError):
    pass


@dataclass(frozen=True)
class Usage:
    seconds: float
    cost_usd: float | None = None
    # Every input token, cached ones included. The cached counts and the reasoning tokens are
    # parts of the input and output totals, not additions to them.
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None
    reasoning_tokens: int | None = None
    # Models the CLI reported as having answered. Empty when it does not say.
    models: tuple[str, ...] = ()

    @property
    def tokens(self) -> int:
        return (self.input_tokens or 0) + (self.output_tokens or 0)

    def since(self, earlier: Usage) -> Usage:
        """This usage without `earlier`, for a CLI whose report covers the whole session. A count
        lower than before means the CLI started counting again, so the report stands as it is."""
        names = ("cost_usd", *TOKEN_FIELDS)
        pairs = {n: (getattr(self, n), getattr(earlier, n)) for n in names}
        if any((now or 0) < (before or 0) for now, before in pairs.values()):
            return self
        return replace(
            self,
            **{
                n: None if now is None else now - (before or 0)
                for n, (now, before) in pairs.items()
            },
        )


TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_write_tokens",
    "reasoning_tokens",
)
_REROUTED = re.compile(r"model rerouted: (\S+) -> (\S+)")


def claude_usage(env: dict[str, Any], seconds: float) -> tuple[Usage, bool]:
    """Usage from Claude Code's result message, and whether it covers the whole session.

    `modelUsage` counts every model the call used, subagents included, and names them. Like the
    cost, it includes the session's earlier turns when a session is resumed (Claude Code 2.1.277
    and later). Older versions without it report the turn's own `usage`."""
    cost = env.get("total_cost_usd")
    per_model: dict[str, dict[str, Any]] = env.get("modelUsage") or {}
    if per_model:

        def total(*keys: str) -> int:
            return sum(m.get(k) or 0 for m in per_model.values() for k in keys)

        by_output = sorted(per_model, key=lambda m: -(per_model[m].get("outputTokens") or 0))
        return Usage(
            seconds=seconds,
            cost_usd=cost,
            input_tokens=total("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"),
            output_tokens=total("outputTokens"),
            cached_input_tokens=total("cacheReadInputTokens"),
            cache_write_tokens=total("cacheCreationInputTokens"),
            reasoning_tokens=(
                total("thinkingTokens")
                if any("thinkingTokens" in m for m in per_model.values())
                else None
            ),
            models=tuple(by_output),
        ), True
    counts: dict[str, Any] = env.get("usage") or {}
    parts = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return Usage(
        seconds=seconds,
        cost_usd=cost,
        input_tokens=sum(counts.get(k) or 0 for k in parts),
        output_tokens=counts.get("output_tokens"),
        cached_input_tokens=counts.get("cache_read_input_tokens"),
        cache_write_tokens=counts.get("cache_creation_input_tokens"),
    ), False


@dataclass(frozen=True)
class CodexTurn:
    message: str
    usage: Usage | None
    error: str | None
    thread_id: str | None = None


def read_codex_turn(stdout: str, seconds: float) -> CodexTurn:
    message, error, thread_id = "", None, None
    rerouted: str | None = None
    usage = None
    for line in stdout.splitlines():
        try:
            event: dict[str, Any] = json.loads(line)
        except json.JSONDecodeError:
            continue
        match event.get("type"):
            case "thread.started":
                thread_id = event.get("thread_id")
            case "item.completed":
                item = event.get("item", {})
                if item.get("type") == "agent_message":
                    message = str(item.get("text") or "")
                elif item.get("type") == "error" and (
                    found := _REROUTED.search(str(item.get("message")))
                ):
                    rerouted = found.group(2)
            case "turn.completed":
                error = None
                counts: dict[str, Any] = event.get("usage") or {}
                usage = Usage(
                    seconds=seconds,
                    input_tokens=counts.get("input_tokens"),
                    output_tokens=counts.get("output_tokens"),
                    cached_input_tokens=counts.get("cached_input_tokens"),
                    cache_write_tokens=counts.get("cache_write_input_tokens"),
                    reasoning_tokens=counts.get("reasoning_output_tokens"),
                )
            case "turn.failed":
                failure: dict[str, Any] = event.get("error") or {}
                error = str(failure.get("message") or "Codex turn failed")
            case "error":
                error = str(event.get("message") or "Codex error")
            case _:
                pass
    if usage and rerouted:
        usage = replace(usage, models=(rerouted,))
    return CodexTurn(message, usage, error, thread_id)


class Backend(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str | None: ...

    @property
    def reasoning_effort(self) -> str | None: ...

    def complete(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> tuple[dict[str, Any], Usage]: ...


def _run(cmd: list[str], stdin: str, cwd: str) -> str:
    """A tool-free compile call in an empty temporary directory, so no repository is involved
    and no workspace trust is needed."""
    out = launch(cmd, stdin, cwd, TIMEOUT_S)
    if out.returncode in (124, 127) and not out.stdout:
        raise BackendError(out.stderr)
    if out.returncode != 0:
        reason = read_codex_turn(out.stdout, 0).error if cmd[0] == "codex" else None
        raise BackendError(f"`{cmd[0]}` exited {out.returncode}: {reason or _failure_reason(out)}")
    return out.stdout


def _failure_reason(out: subprocess.CompletedProcess[str]) -> str:
    """Agent CLIs print a JSON envelope even on failure; its `result` is the readable reason."""
    try:
        env = json.loads(out.stdout)
    except json.JSONDecodeError:
        env = None
    if isinstance(env, dict) and env.get("result"):  # pyright: ignore[reportUnknownMemberType]
        return str(env["result"])[-800:]  # pyright: ignore[reportUnknownArgumentType]
    return (out.stderr or out.stdout).strip()[-800:]


@dataclass(frozen=True)
class ClaudeCli:
    model: str | None = None
    name: str = "claude"
    reasoning_effort: str | None = None

    def complete(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> tuple[dict[str, Any], Usage]:
        cmd = [
            "claude",
            "-p",
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(schema),
            "--system-prompt",
            system,
            "--tools",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]
        if self.model:
            cmd += ["--model", self.model]
        if self.reasoning_effort:
            cmd += ["--effort", self.reasoning_effort]
        start = time.monotonic()
        with tempfile.TemporaryDirectory() as cwd:
            raw = _run(cmd, prompt, cwd)
        try:
            env: dict[str, Any] = json.loads(raw)
        except json.JSONDecodeError as e:
            raise BackendError(f"claude returned non-JSON output: {raw[:300]}") from e
        if env.get("is_error") or not isinstance(env.get("structured_output"), dict):
            raise BackendError(f"claude returned no structured output: {env.get('result')}")
        return env["structured_output"], claude_usage(env, time.monotonic() - start)[0]


@dataclass(frozen=True)
class CodexCli:
    model: str | None = None
    name: str = "codex"
    reasoning_effort: str | None = None

    def complete(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> tuple[dict[str, Any], Usage]:
        start = time.monotonic()
        with tempfile.TemporaryDirectory() as cwd:
            schema_path = Path(cwd, "schema.json")
            out_path = Path(cwd, "out.json")
            schema_path.write_text(json.dumps(schema))
            cmd = [
                "codex",
                "exec",
                "--skip-git-repo-check",
                # A compile is a tool-free text-to-JSON call. The user's config would load
                # plugins, skills, and MCP servers into every compile, and its default model.
                "--ignore-user-config",
                "--ignore-rules",
                "--sandbox",
                "read-only",
                "--ephemeral",
                "--json",
                "--output-schema",
                str(schema_path),
                "-o",
                str(out_path),
                "-",
            ]
            if self.model:
                cmd[2:2] = ["--model", self.model]
            if self.reasoning_effort:
                cmd[2:2] = ["-c", f"model_reasoning_effort={json.dumps(self.reasoning_effort)}"]
            stdout = _run(cmd, f"{system}\n\n{prompt}", cwd)
            text = out_path.read_text() if out_path.exists() else ""
        try:
            data, _ = json.JSONDecoder().raw_decode(text.strip())
        except json.JSONDecodeError as e:
            raise BackendError(f"codex returned non-JSON output: {text[:300]}") from e
        seconds = time.monotonic() - start
        return data, read_codex_turn(stdout, seconds).usage or Usage(seconds=seconds)


BACKENDS = {"claude": ClaudeCli, "codex": CodexCli}
DEFAULT_MODELS: dict[str, str] = {"claude": "sonnet"}


def make_backend(name: str, model: str | None, effort: str | None = None) -> Backend | None:
    if name == "offline":
        return None
    if name not in BACKENDS:
        raise BackendError(f"unknown backend {name!r}; choose from offline, {', '.join(BACKENDS)}")
    return BACKENDS[name](model=model or DEFAULT_MODELS.get(name), reasoning_effort=effort)
