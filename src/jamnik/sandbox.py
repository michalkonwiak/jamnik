"""Confinement for the repository's own check commands. See docs/SECURITY-MODEL.md.

A trusted check command may still execute code the agent changed (tests, build scripts). On
macOS each check runs under a Seatbelt profile (`sandbox-exec`, part of the OS):

- no network beyond localhost and Unix sockets in the check's own temporary directory;
- writes only inside the repository or worktree being checked, a private temporary directory,
  and package-manager caches; never to the repository's `.git` or agent configuration, and
  never to JAMNIK's own store;
- no reads of credential locations (SSH, cloud CLIs, agent CLI sign-ins, keychains);
- no AppleEvents and no LaunchServices, so a check cannot start an app outside the sandbox;
- package managers in offline mode (`OFFLINE`), so they install from their caches.

Other platforms have no sandbox yet; checks there run unconfined and the evidence says so.
`JAMNIK_CHECK_SANDBOX` selects the mode: `auto` (default: confine when the OS supports it),
`require` (refuse to run a check unconfined), or `off`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from jamnik import store

MODE_ENV = "JAMNIK_CHECK_SANDBOX"
MODES = ("auto", "require", "off")
SEATBELT = "macos-seatbelt"
NONE = "none"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"

# Writable for package managers that cache downloads outside the repository. Code under check
# can write here, so a poisoned cache entry is a residual risk (docs/SECURITY-MODEL.md).
CACHES = (
    ".cache",
    "Library/Caches",
    ".npm",
    "Library/pnpm",
    ".local/share/pnpm",
    ".bun/install/cache",
    ".cargo/registry",
    ".cargo/git",
    "go/pkg/mod",
    ".gradle/caches",
    ".m2/repository",
)

# Never readable or writable: credentials and sign-in state of common tools.
SECRETS = (
    ".ssh",
    ".aws",
    ".azure",
    ".gnupg",
    ".kube",
    ".docker",
    ".netrc",
    ".git-credentials",
    ".config/git/credentials",
    ".config/gh",
    ".config/gcloud",
    ".claude",
    ".claude.json",
    ".codex",
    "Library/Keychains",
)

# The sandbox has no network, so package managers are told to use their caches instead of
# failing on DNS: a fresh worktree creates its environment from what the user already has.
OFFLINE = {
    "UV_OFFLINE": "1",
    "PIP_NO_INDEX": "1",
    "npm_config_offline": "true",
    "YARN_ENABLE_OFFLINE_MODE": "1",
    "CARGO_NET_OFFLINE": "true",
    "GOPROXY": "off",
}

# Inside the checked tree: writable by nothing that runs as a check.
PROTECTED = (".git", ".claude", ".codex", ".mcp.json")


# Output that a sandbox denial produces: no DNS, no network, a package manager held offline, or a
# file operation refused. A check failing with one of these may be the sandbox, not the code.
BLOCKED = re.compile(
    r"Operation not permitted|\bEPERM\b|nodename nor servname|Could not resolve host"
    r"|getaddrinfo|ENOTFOUND|EAI_AGAIN|dns error|Temporary failure in name resolution"
    r"|Network is unreachable|network connectivity is disabled|ENOTCACHED",
    re.IGNORECASE,
)


def blocked(tail: str) -> str | None:
    """The denial a failed confined check printed, if any."""
    found = BLOCKED.search(tail)
    return found.group(0) if found else None


class Unavailable(RuntimeError):
    """The mode is `require` and this machine cannot confine a check."""


def mode() -> str:
    value = os.environ.get(MODE_ENV, "auto").strip().lower() or "auto"
    if value not in MODES:
        raise ValueError(f"{MODE_ENV} must be one of {', '.join(MODES)}, not {value!r}")
    return value


@cache
def available() -> bool:
    """Whether Seatbelt can confine a process here. It cannot inside another sandbox."""
    if sys.platform != "darwin" or not Path(SANDBOX_EXEC).exists():
        return False
    try:
        probe = subprocess.run(
            [SANDBOX_EXEC, "-p", "(version 1)(allow default)", "/usr/bin/true"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def kind() -> str:
    """The confinement a check would get now: `macos-seatbelt` or `none`."""
    return SEATBELT if mode() != "off" and available() else NONE


def _quote(path: Path | str) -> str:
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _real(path: Path | str) -> Path:
    return Path(os.path.realpath(path))


def _user_cache_dir() -> Path | None:
    """macOS's per-user cache directory under /var/folders (clang and Xcode tools write there)."""
    getconf = shutil.which("getconf")
    if getconf is None:
        return None
    out = subprocess.run(
        [getconf, "DARWIN_USER_CACHE_DIR"], capture_output=True, text=True, check=False
    )
    value = out.stdout.strip()
    return _real(value) if out.returncode == 0 and value else None


def profile(root: Path, tmp: Path, home: Path | None = None) -> str:
    """The Seatbelt profile for checking `root`. Later rules take precedence over earlier ones."""
    home = _real(home or Path.home())
    root, tmp = _real(root), _real(tmp)
    writable = [tmp, *(home / c for c in CACHES)]
    if (cache_dir := _user_cache_dir()) is not None:
        writable.append(cache_dir)
    lines = [
        "(version 1)",
        "(allow default)",
        "(deny network-outbound)",
        '(allow network-outbound (remote ip "localhost:*"))',
        f"(allow network-outbound (remote unix-socket (subpath {_quote(tmp)})))",
        "(deny appleevent-send)",
        '(deny mach-lookup (global-name "com.apple.coreservices.launchservicesd"))',
        "(deny file-write*)",
        '(allow file-write* (subpath "/dev"))',
        *(f"(allow file-write* (subpath {_quote(p)}))" for p in writable),
        # After the caches, so a store kept under one stays read-only; before the root, because
        # a run's worktree lives inside the store's directory.
        f"(deny file-write* (subpath {_quote(_real(store.db_path().parent))}))",
        f"(allow file-write* (subpath {_quote(root)}))",
        *(f"(deny file-write* (subpath {_quote(root / p)}))" for p in PROTECTED),
        *(f"(deny file-read* file-write* (subpath {_quote(home / s)}))" for s in SECRETS),
    ]
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class Confined:
    argv: list[str]
    env: dict[str, str]
    kind: str


@contextmanager
def confine(argv: list[str], root: Path, env: dict[str, str]) -> Generator[Confined]:
    """Wrap a check's argv for the current mode. The check gets its own temporary directory
    (`TMPDIR`), removed afterwards. Raises `Unavailable` in `require` mode without a sandbox."""
    current = mode()
    if current == "off" or not available():
        if current == "require":
            raise Unavailable(
                f"{MODE_ENV}=require, but this machine cannot sandbox check commands"
                " (macOS Seatbelt only; not inside another sandbox)"
            )
        yield Confined(argv, env, NONE)
        return
    with tempfile.TemporaryDirectory(prefix="jamnik-check-") as tmp:
        sb = profile(root, Path(tmp))
        yield Confined(
            [SANDBOX_EXEC, "-p", sb, *argv],
            {**env, **OFFLINE, "TMPDIR": str(_real(tmp)) + "/"},
            SEATBELT,
        )
