"""How JAMNIK may touch model providers. See docs/PROVIDER-COMPLIANCE.md and ADR 0012.

JAMNIK starts the user's own `claude` and `codex` binaries, unmodified, with the user's
environment. It never reads, stores, forwards, or replaces their credentials: the CLI signs in
through its own flow. These rules are enforced by `tests/test_provider_compliance.py`.

Credentials in the environment still reach the agent CLIs, because a CLI signed in with an API
key needs them. They do not reach the repository's own check commands, which run code from the
repository under test (OpenAI's Codex docs warn against exposing keys to such code).
"""

from __future__ import annotations

import os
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
