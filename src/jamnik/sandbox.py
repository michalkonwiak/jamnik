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

import contextlib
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

from jamnik import store, trust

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

# The only places under the home directory a check may read, besides the checked repository:
# toolchains, package caches, and tool configuration. Everything else there (shell history,
# app data, documents, other projects) stays unreadable, because a check's output reaches
# the agent's fix prompt and, through it, a model provider.
HOME_READABLE = (
    *CACHES,
    ".local",
    ".config",
    ".gitconfig",
    ".gitignore_global",
    ".cargo",
    ".rustup",
    ".nvm",
    ".volta",
    ".fnm",
    ".pyenv",
    ".asdf",
    ".bun",
    ".deno",
    ".sdkman",
    "go",
    ".gradle",
    ".m2",
    ".swiftpm",
    ".pnpm-store",
    "Library/Preferences",
    "Library/Developer",
    "Library/Application Support/fnm",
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
    ".npmrc",
    ".pypirc",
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

MACH_DENIED = (
    "com.apple.coreservices.launchservicesd",
    "com.apple.pasteboard.1",
    "com.apple.SecurityServer",
    "com.apple.securityd",
)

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


# Denials that do not make a check fail. Apple's command-line shims (`/usr/bin/make`, `git`,
# `clang`, ...) refresh xcrun's lookup cache in the user's temporary directory and carry on
# when they cannot. Allowing that write would let a check rewrite which binary `make` or `git`
# runs outside the sandbox, so the write stays denied and its message is ignored.
HARMLESS = re.compile(
    r"^.*couldn't create cache file '[^'\n]*/xcrun_db[^'\n]*' \(errno=Operation not permitted\).*$",
    re.MULTILINE,
)


def blocked(tail: str) -> str | None:
    """The denial a failed confined check printed, if any, other than a harmless one."""
    found = BLOCKED.search(HARMLESS.sub("", tail))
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


CONFINED = (
    "checks run in the macOS sandbox: no network except localhost, writes only inside the "
    "repository, no access to credentials or the rest of your home directory"
)
UNCONFINED = (
    "checks run WITHOUT a sandbox, with your full user permissions: the network, your files, "
    "and credentials the code can find"
)


def describe(confinement: str) -> str:
    """What a confinement means for the user, in one sentence. The only wording JAMNIK uses,
    so an unconfined check is never presented as a safe mode."""
    return CONFINED if confinement == SEATBELT else UNCONFINED


def why_unconfined() -> str:
    """Why checks would run unconfined now, or an empty string when they would not."""
    try:
        current = mode()
    except ValueError as e:
        return str(e)
    if current == "off":
        return f"{MODE_ENV}=off"
    if not available():
        return (
            "the sandbox is macOS only"
            if sys.platform != "darwin"
            else "macOS refused to start the sandbox (JAMNIK is probably inside another sandbox)"
        )
    return ""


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


def _linked_config(home: Path) -> set[Path]:
    """Targets of links one level inside `~/.config` and `~/.config/git`, where dotfile
    managers put them. Only the targets become readable, not the directories they live in."""
    found: set[Path] = set()
    for folder in (home / ".config", home / ".config" / "git"):
        with contextlib.suppress(OSError):
            for entry in folder.iterdir():
                if entry.is_symlink():
                    found.add(_real(entry))
    return found


def profile(root: Path, tmp: Path, home: Path | None = None) -> str:
    """The Seatbelt profile for checking `root`. Later rules take precedence over earlier ones."""
    home = _real(home or Path.home())
    root, tmp = _real(root), _real(tmp)
    writable = [tmp, *(home / c for c in CACHES)]
    # A link such as ~/.gitconfig -> ~/.dotfiles/gitconfig is checked at its target.
    readable = sorted(
        {p for c in HOME_READABLE for p in (home / c, _real(home / c))}
        | _linked_config(home)
        | {root, _real(trust.origin(root)), tmp}
    )
    if (cache_dir := _user_cache_dir()) is not None:
        writable.append(cache_dir)
    lines = [
        "(version 1)",
        "(allow default)",
        "(deny network-outbound)",
        '(allow network-outbound (remote ip "localhost:*"))',
        f"(allow network-outbound (remote unix-socket (subpath {_quote(tmp)})))",
        "(deny appleevent-send)",
        # LaunchServices would start an app outside the sandbox; the pasteboard and the
        # security daemon would hand out the clipboard and keychain items.
        *(f'(deny mach-lookup (global-name "{name}"))' for name in MACH_DENIED),
        "(deny file-write*)",
        '(allow file-write* (subpath "/dev"))',
        *(f"(allow file-write* (subpath {_quote(p)}))" for p in writable),
        # After the caches, so a store kept under one stays read-only; before the root, because
        # a run's worktree lives inside the store's directory.
        f"(deny file-write* (subpath {_quote(_real(store.db_path().parent))}))",
        f"(allow file-write* (subpath {_quote(root)}))",
        *(f"(deny file-write* (subpath {_quote(root / p)}))" for p in PROTECTED),
        f"(deny file-read-data (subpath {_quote(home)}))",
        *(f"(allow file-read-data (subpath {_quote(p)}))" for p in readable),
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
