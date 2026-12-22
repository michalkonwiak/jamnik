"""How JAMNIK may touch model providers. See docs/PROVIDER-COMPLIANCE.md and ADR 0012.

JAMNIK starts the user's own `claude` and `codex` binaries, unmodified, with the user's
environment. It never reads, stores, forwards, or replaces their credentials: the CLI signs in
through its own flow. These rules are enforced by `tests/test_provider_compliance.py`.

Credentials in the environment still reach the agent CLIs, because a CLI signed in with an API
key needs them. They do not reach the repository's own check commands, which run code from the
repository under test (OpenAI's Codex docs warn against exposing keys to such code).

Every agent CLI process starts through `launch` or `ask_app_server`, which refuse, before anything runs, an argv
that would change how the CLI signs in or switch off its sandbox or permission checks.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Mapping
from typing import Any, cast

from jamnik import core_version

INNER_ENV = "JAMNIK_INNER"
STOP_GRACE_S = 5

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


# Environment variable names that usually hold a secret. Their values stay in the environment
# (a local test database may need its password) but are masked in any output JAMNIK stores or
# shows an agent.
SECRET_NAME = re.compile(
    r"TOKEN|SECRET|PASSW|API_?KEY|ACCESS_?KEY|PRIVATE|CREDENTIAL|AUTH|SESSION|COOKIE|DSN",
    re.IGNORECASE,
)
# Secret formats that are recognisable in text wherever they come from.
SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----"
    r"|\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}|\bnpm_[A-Za-z0-9]{30,}",
    re.DOTALL,
)
MIN_SECRET = 8


def redact(text: str, env: Mapping[str, str] | None = None) -> str:
    """`text` with secret values masked: values of secret-named variables in `env` (and of
    the provider credentials, which checks never get but an agent may print), and tokens in a
    recognisable format."""
    env = os.environ if env is None else env
    values = {
        (name, value)
        for name, value in {**os.environ, **env}.items()
        if len(value) >= MIN_SECRET
        and not value.startswith("/")  # a path, such as SSH_AUTH_SOCK, is not the secret
        and (SECRET_NAME.search(name) or name in CREDENTIAL_ENV)
    }
    for name, value in sorted(values, key=lambda nv: -len(nv[1])):
        text = text.replace(value, f"[redacted {name}]")
    return SECRET_TEXT.sub("[redacted]", text)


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
SAFE_CONFIG_KEYS = frozenset(
    {
        "approval_policy",
        "sandbox_mode",
        "model_reasoning_effort",
        "default_permissions",
        "permissions.jamnik",
        "shell_environment_policy.ignore_default_excludes",
        "model_auto_compact_token_limit",
        "features.shell_snapshot",
    }
)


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
            if key == "default_permissions" and setting != '"jamnik"':
                raise PolicyViolation(f"codex permission profile {setting} is not allowed")
            if key == "shell_environment_policy.ignore_default_excludes" and setting != "false":
                raise PolicyViolation("codex commands may not get variables named like secrets")
            if key == "features.shell_snapshot" and setting != "false":
                raise PolicyViolation("codex may not copy the user's shell into a session")
            if key == "permissions.jamnik":
                from jamnik.guard import check_profile  # guard starts the CLI through this module

                check_profile(setting)


def launch(
    cmd: list[str],
    stdin: str,
    cwd: str,
    timeout: int,
    watch: Callable[[str], bool] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Start a provider CLI: argv checked, the user's environment, never a shell.
    `TMPDIR` alone is its own: a session that may write may read there too, and the user's holds
    files of every other program.
    A missing binary or a timeout comes back as a failed process, not an exception.

    `watch` sees each line of output as it is written. When it returns False the CLI is asked to
    stop: that is how a budget holds in the middle of a turn. The process stays in JAMNIK's own
    process group, so cancelling a run still reaches it."""
    check_argv(cmd)
    if not shutil.which(cmd[0]):
        return subprocess.CompletedProcess(cmd, 127, "", f"`{cmd[0]}` is not on PATH")
    # Files, not pipes, for the two streams nobody reads meanwhile: neither side can block.
    with (
        tempfile.TemporaryFile("w+") as given,
        tempfile.TemporaryFile("w+") as errors,
        tempfile.TemporaryDirectory(prefix="jamnik-agent-", ignore_cleanup_errors=True) as own,
    ):
        given.write(stdin)
        given.seek(0)
        lines: list[str] = []
        expired = threading.Event()
        with subprocess.Popen(
            cmd,
            stdin=given,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            errors="replace",
            cwd=cwd,
            env=agent_env() | {"TMPDIR": os.path.realpath(own)},
        ) as process:

            def expire() -> None:
                expired.set()
                process.kill()

            limit = threading.Timer(timeout, expire)
            limit.start()
            try:
                assert process.stdout
                for line in process.stdout:
                    lines.append(line)
                    if watch and not watch(line):
                        _stop(process)
                        break
                process.wait()
            finally:
                limit.cancel()
                if process.poll() is None:
                    process.kill()
        errors.seek(0)
        told = errors.read()
    if expired.is_set():
        return subprocess.CompletedProcess(cmd, 124, "".join(lines), f"timed out after {timeout}s")
    return subprocess.CompletedProcess(cmd, process.returncode, "".join(lines), told)


def _stop(process: subprocess.Popen[str]) -> None:
    process.terminate()
    try:
        process.wait(timeout=STOP_GRACE_S)
    except subprocess.TimeoutExpired:
        process.kill()


# The Codex App Server requests JAMNIK may send: account-level reads that start no thread, make
# no model call, and touch no sign-in (ADR 0025). Everything else on that interface is refused.
APP_SERVER_READS = frozenset({"model/list", "account/rateLimits/read"})


def ask_app_server(reads: list[str], timeout: float) -> dict[str, Any]:
    """The results of read-only Codex App Server requests by method name, over its default stdio
    transport. A request that fails, or that this CLI version does not know, is left out."""
    if refused := set(reads) - APP_SERVER_READS:
        raise PolicyViolation(f"codex app-server may not be asked for {sorted(refused)}")
    cmd = ["codex", "app-server"]
    check_argv(cmd)
    if not shutil.which("codex"):
        return {}
    hello = {"clientInfo": {"name": "jamnik", "title": "JAMNIK", "version": core_version()}}
    messages: list[dict[str, Any]] = [
        {"id": 0, "method": "initialize", "params": hello},
        {"method": "initialized"},
        *({"id": i, "method": m, "params": {}} for i, m in enumerate(reads, 1)),
    ]
    results: dict[str, Any] = {}
    with (
        tempfile.TemporaryDirectory() as cwd,
        subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            cwd=cwd,
            env=agent_env(),
        ) as server,
    ):
        assert server.stdin
        assert server.stdout
        # Reading blocks, so the time limit has to come from outside the loop.
        limit = threading.Timer(timeout, server.kill)
        limit.start()
        try:
            for message in messages:
                server.stdin.write(json.dumps(message) + "\n")
            server.stdin.flush()
            waiting = set(range(len(reads) + 1))
            for line in server.stdout:
                try:
                    reply = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(reply, dict):
                    continue
                answer = cast(dict[str, Any], reply)
                if "method" in answer or answer.get("id") not in waiting:
                    continue  # a notification, or a request to the client, which gets no answer
                waiting.discard(answer["id"])
                if answer["id"] and "result" in answer:
                    results[reads[answer["id"] - 1]] = answer["result"]
                if not waiting:
                    break
        except BrokenPipeError:
            pass  # the CLI does not know the command and already exited
        finally:
            limit.cancel()
            server.kill()
    return results
