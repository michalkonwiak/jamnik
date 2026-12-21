"""Why an agent or model call failed, in terms a user can act on.

The CLIs report quota, sign-in, and install problems as free text. The markers below come from
real failures (quota markers from the benchmark runs that exhausted both providers' limits);
anything unrecognized is `other` and keeps the original text.
"""

from __future__ import annotations

from enum import StrEnum

from jamnik.ir import Model


class FailureKind(StrEnum):
    LIMIT = "limit"
    AUTH = "auth"
    MISSING = "missing"
    TIMEOUT = "timeout"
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
    flat = text.lower().replace(" ", "")
    return any(m in flat for m in _LIMIT)


def classify(error: str, agent: str) -> Failure:
    flat = error.lower().replace(" ", "")
    if rate_limited(error):
        return Failure(
            kind=FailureKind.LIMIT,
            advice=f"{agent} reached its usage limit. Retry once the limit resets.",
        )
    if any(m in flat for m in _AUTH):
        login = "claude, then /login" if agent == "claude" else "codex login"
        return Failure(
            kind=FailureKind.AUTH,
            advice=f"{agent} is not signed in. Run `{login}` in a terminal, then retry.",
        )
    if "isnotonpath" in flat:
        return Failure(
            kind=FailureKind.MISSING,
            advice=f"The {agent} CLI was not found. Install it and sign in, then retry.",
        )
    if "timedout" in flat:
        return Failure(
            kind=FailureKind.TIMEOUT,
            advice="The agent turn hit the time limit. Retry with a smaller task.",
        )
    return Failure(kind=FailureKind.OTHER, advice=f"{agent} stopped with an error; see the note.")
