"""Why an agent or model call failed, in terms a user can act on.

The CLIs report quota, sign-in, and install problems as free text. The markers below come from
real failures (quota markers from the benchmark runs that exhausted both providers' limits);
anything unrecognized is `other` and keeps the original text.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from jamnik.ir import Model


class FailureKind(StrEnum):
    LIMIT = "limit"
    AUTH = "auth"
    MISSING = "missing"
    TIMEOUT = "timeout"
    UNTRUSTED = "untrusted"
    UNPROTECTED = "unprotected"
    UNSUPPORTED = "unsupported"
    OTHER = "other"


class Failure(Model):
    kind: FailureKind
    advice: str


# `rate_limit` and `authentication_failed` are error categories in Claude Code's `-p` output.
_LIMIT = (
    "hityour",
    "ratelimit",
    "rate_limit",
    "usagelimit",
    '"api_error_status":429',
    "quotaexceeded",
)
_AUTH = (
    "notloggedin",
    "/login",
    "invalidapikey",
    "unauthorized",
    "codexlogin",
    "authentication_failed",
)


def rate_limited(text: str) -> bool:
    return any(m in _flat(text) for m in _LIMIT)


def login_command(agent: str) -> str:
    """The CLI's own sign-in command. JAMNIK never signs in for the user (ADR 0012)."""
    return "claude auth login" if agent == "claude" else "codex login"


# (matches the error text, kind, advice for the agent). The first rule that matches wins.
_RULES: list[tuple[Callable[[str], bool], FailureKind, Callable[[str], str]]] = [
    (
        lambda e: e.startswith("workspace trust:") and "differs from the trusted one" in e,
        FailureKind.UNTRUSTED,
        lambda _: (
            "The agent wrote agent configuration (hooks, MCP servers, or permissions) "
            "into its worktree. JAMNIK stopped before anything loaded it. Read the diff, then "
            "drop this run."
        ),
    ),
    (
        lambda e: e.startswith("workspace trust:"),
        FailureKind.UNTRUSTED,
        lambda _: (
            "JAMNIK runs nothing in a repository you have not trusted, or whose checks "
            "or agent configuration changed. Review it and trust it, then retry."
        ),
    ),
    (
        lambda e: e.startswith("agent guard:"),
        FailureKind.UNPROTECTED,
        lambda _: (
            "JAMNIK did not start the agent, because nothing would keep it out of your .env files "
            "and keys. `jamnik doctor` shows what failed."
        ),
    ),
    (
        rate_limited,
        FailureKind.LIMIT,
        lambda a: f"{a} reached its usage limit. Retry once the limit resets.",
    ),
    (
        lambda e: any(m in _flat(e) for m in _AUTH),
        FailureKind.AUTH,
        lambda a: f"{a} is not signed in. Run `{login_command(a)}` in a terminal, then retry.",
    ),
    (
        lambda e: "isnotonpath" in _flat(e),
        FailureKind.MISSING,
        lambda a: f"The {a} CLI was not found. Install it and sign in, then retry.",
    ),
    (
        # clap (Codex) and commander (Claude Code) wording for an option the CLI does not know.
        lambda e: any(m in _flat(e) for m in ("unexpectedargument", "unknownoption")),
        FailureKind.UNSUPPORTED,
        lambda a: (
            f"The installed {a} CLI does not accept an option JAMNIK passes. Run "
            "`jamnik doctor` to see which one, then update the CLI, or JAMNIK if the CLI is newer."
        ),
    ),
    (
        lambda e: "timedout" in _flat(e),
        FailureKind.TIMEOUT,
        lambda _: "The agent turn hit the time limit. Retry with a smaller task.",
    ),
]


def _flat(text: str) -> str:
    return text.lower().replace(" ", "")


def classify(error: str, agent: str) -> Failure:
    for matches, kind, advice in _RULES:
        if matches(error):
            return Failure(kind=kind, advice=advice(agent))
    return Failure(kind=FailureKind.OTHER, advice=f"{agent} stopped with an error; see the note.")
