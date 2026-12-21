"""How JAMNIK may touch model providers. See docs/PROVIDER-COMPLIANCE.md and ADR 0012.

JAMNIK starts the user's own `claude` and `codex` binaries, unmodified, with the user's
environment. It never reads, stores, forwards, or replaces their credentials: the CLI signs in
through its own flow. These rules are enforced by `tests/test_provider_compliance.py`.

Credentials in the environment still reach the agent CLIs, because a CLI signed in with an API
key needs them. They do not reach the repository's own check commands, which run code from the
repository under test (OpenAI's Codex docs warn against exposing keys to such code).

Every agent CLI process starts through `launch`, which refuses, before anything runs, an argv
that would change how the CLI signs in or switch off its sandbox or permission checks.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping

INNER_ENV = "JAMNIK_INNER"

# Environment variables that carry a model provider credential, from the providers' own docs:
# Claude Code authentication, Codex authentication, and Codex non-interactive mode.
CREDENTIAL_ENV = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_IDENTITY_TOKEN_FILE",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "CODEX_ACCESS_TOKEN",
    }
)


def agent_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment for an agent CLI: the user's own, unchanged, plus the recursion guard.
    JAMNIK adds no credential and removes none, so the CLI authenticates exactly as it would
    in the user's terminal."""
    return {**(os.environ if base is None else base), INNER_ENV: "1"}


def check_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment for a repository's own check commands, without provider credentials
    and without an activated virtualenv that belongs to JAMNIK rather than the repository."""
    env = dict(os.environ if base is None else base)
    for name in CREDENTIAL_ENV | {"VIRTUAL_ENV"}:
        env.pop(name, None)
    return env


# Options that change how a CLI authenticates, load settings JAMNIK did not choose, or remove
# the sandbox or the permission checks. From the Claude Code CLI reference and permission
# modes, and the Codex CLI reference and sandbox docs.
FORBIDDEN_FLAGS = frozenset(
    {
        "--bare",
        "--settings",
        "--setting-sources",
        "--dangerously-skip-permissions",
        "--allow-dangerously-skip-permissions",
        "--dangerously-bypass-approvals-and-sandbox",
        "--yolo",
        "--trust",
        "--profile",
    }
)
SAFE_SANDBOXES = frozenset({"read-only", "workspace-write"})
SAFE_PERMISSION_MODES = frozenset({"default", "acceptEdits", "plan"})
# Codex `-c key=value` overrides JAMNIK may pass. Everything else, including login, auth,
# credential storage, base URLs, and model providers, is refused.
SAFE_CONFIG_KEYS = frozenset({"approval_policy", "sandbox_mode", "model_reasoning_effort"})


class PolicyViolation(RuntimeError):
    """JAMNIK tried to start a provider CLI in a way ADR 0012 forbids. A bug, never a user
    error: the process is not started."""


def check_argv(cmd: list[str]) -> None:
    if cmd[0] not in {"claude", "codex"}:
        raise PolicyViolation(f"only the claude and codex CLIs may be launched, not {cmd[0]!r}")
    for flag, value in zip(cmd, [*cmd[1:], ""], strict=True):
        name = flag.split("=", 1)[0]
        if name in FORBIDDEN_FLAGS or name.startswith(("--dangerously", "--allow-dangerously")):
            raise PolicyViolation(f"{cmd[0]} may not be started with {name}")
        if name == "--sandbox" and value not in SAFE_SANDBOXES:
            raise PolicyViolation(f"codex sandbox {value!r} is not allowed")
        if name == "--permission-mode" and value not in SAFE_PERMISSION_MODES:
            raise PolicyViolation(f"claude permission mode {value!r} is not allowed")
        if name in {"-c", "--config"}:
            key, _, setting = value.partition("=")
            if key not in SAFE_CONFIG_KEYS:
                raise PolicyViolation(f"codex config override {key!r} is not allowed")
            if key == "sandbox_mode" and setting.strip('"') not in SAFE_SANDBOXES:
                raise PolicyViolation(f"codex sandbox {setting!r} is not allowed")
            if key == "approval_policy" and setting.strip('"') not in {"never", "on-request"}:
                raise PolicyViolation(f"codex approval policy {setting!r} is not allowed")


def launch(cmd: list[str], stdin: str, cwd: str, timeout: int) -> subprocess.CompletedProcess[str]:
    """Start a provider CLI: argv checked, the user's environment unchanged, never a shell.
    A missing binary or a timeout comes back as a failed process, not an exception."""
    check_argv(cmd)
    if not shutil.which(cmd[0]):
        return subprocess.CompletedProcess(cmd, 127, "", f"`{cmd[0]}` is not on PATH")
    try:
        return subprocess.run(
            cmd,
            input=stdin,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout,
            env=agent_env(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"timed out after {timeout}s")
