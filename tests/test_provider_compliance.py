"""The provider rules in docs/PROVIDER-COMPLIANCE.md, enforced on the code instead of trusted.

JAMNIK runs the user's own agent CLIs unmodified. It must not read, store, forward, or replace
their credentials, change how they authenticate, or hand those credentials to repository code.
"""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from jamnik import agents, backends, guard, providers, store, trust, verify
from jamnik.repo import scan

ROOT = Path(__file__).parent.parent
SOURCES = [
    *ROOT.glob("src/jamnik/**/*.py"),
    # Not the upstream repositories evals/real clones for benchmark tasks: not JAMNIK's code.
    *(p for p in ROOT.glob("evals/**/*.py") if "evals/real/cache" not in p.as_posix()),
    *ROOT.glob("desktop/src/**/*.ts"),
    *ROOT.glob("desktop/src/**/*.tsx"),
    *ROOT.glob("desktop/src-tauri/src/**/*.rs"),
]

# Credential stores, auth-mode switches, and endpoint overrides of Claude Code and Codex, and
# the modes that switch off their sandbox or permission prompts entirely. Shipped code has no
# reason to mention any of them.
FORBIDDEN = re.compile(
    r"auth\.json|\.credentials\.json|chatgptAuthTokens|find-generic-password|keychain"
    r"|apiKeyHelper|ANTHROPIC_BASE_URL|OPENAI_BASE_URL|chatgpt_base_url|forced_login"
    r"|cli_auth_credentials_store|setup-token|--bare\b"
    r"|danger-full-access|dangerously|bypassPermissions|--yolo",
    re.IGNORECASE,
)


def test_shipped_code_never_touches_provider_credential_stores_or_auth_settings() -> None:
    assert SOURCES
    hits = [
        f"{path.relative_to(ROOT)}:{n}: {line.strip()}"
        for path in SOURCES
        for n, line in enumerate(path.read_text().splitlines(), 1)
        # providers.py and sandbox.py hold runtime deny lists themselves; tests/test_sandbox.py
        # checks that sandbox.py's entries deny access.
        if FORBIDDEN.search(line) and path.name not in {"providers.py", "sandbox.py"}
    ]
    assert not hits, "\n".join(hits)


def test_credential_variables_are_only_named_in_the_providers_module() -> None:
    names = re.compile("|".join(sorted(providers.CREDENTIAL_ENV)))
    hits = [
        str(path.relative_to(ROOT))
        for path in SOURCES
        if path.name != "providers.py" and names.search(path.read_text())
    ]
    assert not hits


class Spy:
    """Stands in for `subprocess.Popen` and records each agent CLI call."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.real = subprocess.Popen

    def __call__(self, cmd: list[str], **kw: Any) -> subprocess.Popen[str]:
        if cmd[0] not in {"claude", "codex"}:  # git, from the trust check
            return self.real(cmd, **kw)
        self.calls.append((cmd, kw["env"]))
        if "-o" in cmd:
            Path(cmd[cmd.index("-o") + 1]).write_text("{}")
        out = json.dumps({"structured_output": {}, "result": "ok", "session_id": "s"})
        return self.real([sys.executable, "-c", f"print({out!r})"], **kw)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> Spy:
    s = Spy()
    monkeypatch.setattr(providers.subprocess, "Popen", s)
    monkeypatch.setattr(providers.shutil, "which", lambda _: "/usr/bin/true")
    for name in providers.CREDENTIAL_ENV:
        monkeypatch.setenv(name, f"user-{name}")
    return s


def test_agent_clis_get_the_users_environment_unchanged(
    spy: Spy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trust.grant(scan(tmp_path))
    agents.ClaudeAgent().start("task", str(tmp_path), ("make test",))
    agents.ClaudeAgent().resume("s", "fix", str(tmp_path), ("make test",))
    monkeypatch.setattr(guard, "codex_gap", lambda: None)
    agents.CodexAgent().start("task", str(tmp_path), ())
    agents.CodexAgent().resume("s", "fix", str(tmp_path), ())
    backends.ClaudeCli().complete("system", "prompt", {})
    backends.CodexCli().complete("system", "prompt", {})

    assert len(spy.calls) == 6
    for cmd, env in spy.calls:
        assert cmd[0] in {"claude", "codex"}
        own = env.pop("TMPDIR")  # a directory of the session's own, for its commands
        assert Path(own).name.startswith("jamnik-agent-")
        given = providers.agent_env()
        given.pop("TMPDIR", None)
        assert env == given
        for name in providers.CREDENTIAL_ENV:
            assert env[name] == f"user-{name}", f"{cmd[0]} lost or got a replaced {name}"
        flat = " ".join(cmd)
        assert not FORBIDDEN.search(flat), flat
        # Codex may only be told to skip the user's config, never how to sign in.
        assert not re.search(r"-c\s+\S*(login|auth|base_url)", flat), flat


def test_repository_checks_never_see_provider_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in providers.CREDENTIAL_ENV:
        monkeypatch.setenv(name, "secret")
    names = " ".join(sorted(providers.CREDENTIAL_ENV))
    probe = f"import os, sys; sys.exit(sum(n in os.environ for n in '{names}'.split()))"
    # The system interpreter: the check sandbox does not let a check read JAMNIK's own venv.
    python = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else "python3"
    (tmp_path / "Makefile").write_text(
        f'test:\n\t{python} -c "{probe}" || (echo leaked $$?; false)\n'
    )
    trust.grant(scan(tmp_path))
    evidence = verify.run_command("make test", scan(tmp_path))
    assert evidence.exit_code == 0, evidence.tail


def test_local_history_is_readable_only_by_the_user(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    home.mkdir(mode=0o755)
    (home / "jamnik.db").touch(mode=0o644)  # a store made before the rule
    monkeypatch.setenv("JAMNIK_HOME", str(home))
    store.connect().close()
    assert home.stat().st_mode & 0o777 == 0o700
    assert (home / "jamnik.db").stat().st_mode & 0o777 == 0o600


def test_nothing_phones_home() -> None:
    """The privacy notice promises no telemetry: JAMNIK's own code opens no network connection.
    Model traffic goes only through the agent CLIs, which the user signed in to, and `git` talks
    to the user's remote only when the user fetches, pulls, or pushes."""
    network = re.compile(
        r"^\s*(import|from)\s+(socket|urllib|http|requests|httpx|aiohttp)\b"
        r"|\bfetch\(|XMLHttpRequest|WebSocket\(|reqwest|ureq|plugin-http",
        re.MULTILINE,
    )
    cargo = ROOT / "desktop" / "src-tauri" / "Cargo.toml"
    hits = [str(p.relative_to(ROOT)) for p in [*SOURCES, cargo] if network.search(p.read_text())]
    # A maintainer's benchmark script, never shipped or run by JAMNIK: it reads public issue
    # titles for evals/real/tasks.json.
    assert hits == ["evals/real/requests.py"]
