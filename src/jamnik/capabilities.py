"""What the installed agent CLIs support, from their own documented commands. No model calls.

JAMNIK depends on a provider CLI's flags, output format, and sign-in, and each can change in a
release. Rather than finding out mid-run, `probe` asks the CLI:
- `--help` for every subcommand JAMNIK uses, checked against the flags the adapters in
  `agents.py` actually pass (derived from the adapters, so the two cannot drift apart);
- the CLI's own sign-in status command (`claude auth status`, `codex login status`).

Only the sign-in state and method are kept. Account details these commands print (email,
organization) are dropped on read and never stored. A CLI that changes is reported with the
fix, never worked around (ADR 0012, ADR 0016).
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import time

from pydantic import Field

from jamnik.agents import ClaudeAgent, CodexAgent, Limit
from jamnik.ir import Model
from jamnik.providers import launch

PROBE_TIMEOUT_S = 20
SIGN_IN_KEPT_S = 30


class Capability(Model):
    name: str
    installed: bool
    version: str | None = None
    signed_in: bool | None = None  # None: the CLI could not say
    sign_in: str | None = None  # how, as the CLI names it: "claude.ai", "ChatGPT", "API key"
    # Flags JAMNIK passes that this version's help does not list.
    missing: list[str] = Field(default_factory=list[str])


_signed: dict[str, tuple[float, bool]] = {}


def signed_out(name: str) -> bool:
    """Whether the CLI says that nobody is signed in. Asked again after `SIGN_IN_KEPT_S`."""
    program = shutil.which(name) or name
    at, out = _signed.get(program, (0.0, False))
    if not at or time.monotonic() - at > SIGN_IN_KEPT_S:
        out = (_claude_sign_in() if name == "claude" else _codex_sign_in())[0] is False
        _signed[program] = (time.monotonic(), out)
    return out


def _flags(cmd: list[str]) -> list[str]:
    return [a for a in cmd if a.startswith("-") and a != "-" and "=" not in a]


def flags_used(name: str) -> dict[tuple[str, ...], list[str]]:
    """For each help command, the flags JAMNIK's adapter passes to that subcommand."""
    if name == "claude":
        agent = ClaudeAgent(model="m", effort="low")
        cmd = agent._cmd(("make test",), Limit(usd=1))  # pyright: ignore[reportPrivateUsage]
        return {("claude", "--help"): sorted({*_flags(cmd), "--resume"})}
    agent = CodexAgent(model="m", effort="low", read_only=True)
    start = agent._exec(".")  # pyright: ignore[reportPrivateUsage]
    return {
        ("codex", "exec", "--help"): sorted(_flags(start)),
        ("codex", "exec", "resume", "--help"): sorted(_flags(agent._flags())),  # pyright: ignore[reportPrivateUsage]
        ("codex", "sandbox", "--help"): ["--permission-profile"],
    }


def _listed(flag: str, text: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", text) is not None


def _run(cmd: list[str]) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as cwd:
        out = launch(list(cmd), "", cwd, PROBE_TIMEOUT_S)
    return out.returncode, (out.stdout or "") + (out.stderr or "")


def help_text(cmd: list[str]) -> str:
    return _run(cmd)[1]


def _claude_sign_in() -> tuple[bool | None, str | None]:
    code, text = _run(["claude", "auth", "status", "--json"])
    try:
        status = json.loads(text)
    except ValueError:
        return None, None
    if code not in (0, 1) or not isinstance(status, dict) or "loggedIn" not in status:
        return None, None
    method = status.get("authMethod")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return bool(status["loggedIn"]), str(method) if method else None  # pyright: ignore[reportUnknownArgumentType]


def _codex_sign_in() -> tuple[bool | None, str | None]:
    code, text = _run(["codex", "login", "status"])
    found = re.search(r"Logged in using (.+)", text)
    if code == 0:
        return True, found.group(1).strip() if found else None
    return (False, None) if "not logged in" in text.lower() else (None, None)


def probe(name: str) -> Capability:
    code, text = _run([name, "--version"])
    if code == 127:
        return Capability(name=name, installed=False)
    version = text.strip().splitlines()[0] if code == 0 and text.strip() else None
    missing: list[str] = []
    for help_cmd, flags in flags_used(name).items():
        _, help_text = _run(list(help_cmd))
        missing += [f for f in flags if not _listed(f, help_text) and f not in missing]
    signed_in, sign_in = _claude_sign_in() if name == "claude" else _codex_sign_in()
    return Capability(
        name=name,
        installed=True,
        version=version,
        signed_in=signed_in,
        sign_in=sign_in,
        missing=missing,
    )
