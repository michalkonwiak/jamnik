"""LLM backends. Each one runs a coding-agent CLI the user is already signed in to, so
JAMNIK needs no API keys and no provider SDK.

`INNER_ENV` marks child processes so JAMNIK's own prompt hook does not recurse.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

INNER_ENV = "JAMNIK_INNER"
TIMEOUT_S = 300


class BackendError(RuntimeError):
    pass


@dataclass(frozen=True)
class Usage:
    seconds: float
    cost_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class CodexTurn:
    message: str
    usage: Usage | None
    error: str | None
    thread_id: str | None = None


def read_codex_turn(stdout: str, seconds: float) -> CodexTurn:
    message, error, thread_id = "", None, None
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
            case "turn.completed":
                error = None
                counts: dict[str, Any] = event.get("usage") or {}
                usage = Usage(
                    seconds=seconds,
                    input_tokens=counts.get("input_tokens"),
                    output_tokens=counts.get("output_tokens"),
                )
            case "turn.failed":
                failure: dict[str, Any] = event.get("error") or {}
                error = str(failure.get("message") or "Codex turn failed")
            case "error":
                error = str(event.get("message") or "Codex error")
            case _:
                pass
    return CodexTurn(message, usage, error, thread_id)


class Backend(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str | None: ...

    def complete(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> tuple[dict[str, Any], Usage]: ...


def _run(cmd: list[str], stdin: str, cwd: str) -> str:
    if not shutil.which(cmd[0]):
        raise BackendError(f"`{cmd[0]}` is not on PATH")
    try:
        out = subprocess.run(
            cmd,
            input=stdin,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=TIMEOUT_S,
            env={**os.environ, INNER_ENV: "1"},
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise BackendError(f"`{cmd[0]}` timed out after {TIMEOUT_S}s") from e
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
        start = time.monotonic()
        with tempfile.TemporaryDirectory() as cwd:
            raw = _run(cmd, prompt, cwd)
        try:
            env: dict[str, Any] = json.loads(raw)
        except json.JSONDecodeError as e:
            raise BackendError(f"claude returned non-JSON output: {raw[:300]}") from e
        if env.get("is_error") or not isinstance(env.get("structured_output"), dict):
            raise BackendError(f"claude returned no structured output: {env.get('result')}")
        usage: dict[str, Any] = env.get("usage") or {}
        return env["structured_output"], Usage(
            seconds=time.monotonic() - start,
            cost_usd=env.get("total_cost_usd"),
            input_tokens=sum(
                usage.get(k) or 0
                for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            ),
            output_tokens=usage.get("output_tokens"),
        )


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


def make_backend(name: str, model: str | None) -> Backend | None:
    if name == "offline":
        return None
    if name not in BACKENDS:
        raise BackendError(f"unknown backend {name!r}; choose from offline, {', '.join(BACKENDS)}")
    return BACKENDS[name](model=model or DEFAULT_MODELS.get(name))
