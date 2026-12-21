import pytest

from jamnik.failures import FailureKind, classify


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        ("You've hit your usage limit. Upgrade to Pro or try again later.", FailureKind.LIMIT),
        ('{"type":"error","api_error_status":429}', FailureKind.LIMIT),
        ("Rate limit reached for requests", FailureKind.LIMIT),
        ("Invalid API key · Please run /login", FailureKind.AUTH),
        ("Not logged in", FailureKind.AUTH),
        ('{"is_error":true,"error":"rate_limit"}', FailureKind.LIMIT),
        ('{"is_error":true,"error":"authentication_failed"}', FailureKind.AUTH),
        ("`codex` is not on PATH", FailureKind.MISSING),
        ("timed out after 1800s", FailureKind.TIMEOUT),
        ("error: unexpected argument '--ignore-user-config' found", FailureKind.UNSUPPORTED),
        ("error: unknown option '--strict-mcp-config'", FailureKind.UNSUPPORTED),
        ("panicked at src/main.rs:401", FailureKind.OTHER),
    ],
)
def test_agent_errors_map_to_what_the_user_can_do(error: str, kind: FailureKind) -> None:
    assert classify(error, "codex").kind is kind
