"""What an agent may read. See docs/SECURITY-MODEL.md and ADR 0031.

An agent's shell runs as the user, and what it reads goes to the model provider. A sentence in the
prompt does not change that, so JAMNIK relies on what each CLI officially enforces:

- **Codex** runs every command, and its own file tools, under a permission profile in the OS
  sandbox (Seatbelt on macOS, bubblewrap on Linux). JAMNIK passes a profile that starts from
  nothing and adds the workspace, developer tools, and package caches. Secret-looking files in the
  workspace are denied by pattern. Before a session JAMNIK runs `codex sandbox` with the same
  profile against files of its own and starts nothing when one of them can be read.
- **Claude Code** applies permission rules: reading is allowed inside the workspace, and denied for
  secret-looking files. The rules cover its file tools and the file commands it recognises in
  Bash, not a program that opens a file by itself. JAMNIK cannot test them without a model call.

Neither knows a secret in a file with an ordinary name, or one that is in the git history.
"""

from __future__ import annotations

import contextlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

from jamnik.ir import Model
from jamnik.providers import PolicyViolation, launch

MODE_ENV = "JAMNIK_AGENT_GUARD"
CHECK_TIMEOUT_S = 20
PROFILE = "jamnik"

# Names that usually hold a secret, in the glob syntax both CLIs share. Broad on purpose: an
# agent that cannot open `.env.example` says so, and one that reads `.env.prod` cannot unread it.
SECRET_FILES = (
    ".env",
    ".env.*",
    ".envrc",
    ".npmrc",
    ".netrc",
    ".pypirc",
    ".pgpass",
    ".htpasswd",
    ".dockercfg",
    "kubeconfig",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.tfvars",
    "*.tfstate",
    "id_rsa*",
    "id_ed25519*",
    "id_ecdsa*",
    "id_dsa*",
    "credentials.json",
    "credentials.toml",
    "secrets.json",
    "secrets.toml",
    "secrets.yml",
    "secrets.yaml",
    "service-account*.json",
)

# Writable for package managers that cache downloads outside the repository, in an agent's session
# and in a check. Code under check can write here, so a poisoned cache
# entry is a residual risk (docs/SECURITY-MODEL.md).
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

# Outside the workspace, the only places an agent's commands may read. Nothing else in the home
# directory: no shell history, documents, other projects, sign-ins, or JAMNIK's own store.
TOOLS = (
    "/opt/homebrew",
    "/usr/local",
    "/home/linuxbrew",
    "/nix/store",
    "/Library/Developer",
    "/Applications/Xcode.app",
)
HOME_TOOLS = (
    ".local/bin",
    ".local/share/uv",
    ".local/share/mise",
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
    ".gitconfig",
    ".config/git",
)
HOME_SECRETS = (".cargo/credentials", ".cargo/credentials.toml", ".config/git/credentials")
# What only the user may change in a workspace: it would run, or configure an agent, later.
PROTECTED = (".git", ".codex", ".claude", ".agents", ".mcp.json")


class Protection(StrEnum):
    ENFORCED = "enforced"
    RULES = "rules"
    NONE = "none"


SAID = {
    Protection.ENFORCED: "The operating system keeps the agent's commands to this project and your "
    "developer tools. Files named like secrets (.env, keys, credentials) and the rest of your home "
    "directory, your agent skills aside, cannot be read. A secret in an ordinary file, in the git history, or in the "
    "repository's git configuration can.",
    Protection.RULES: "Claude Code's own permission rules keep the agent out of files named like "
    "secrets and out of other folders. They are not an operating system sandbox: a program the "
    "agent runs could still open such a file. JAMNIK has not verified them on this machine.",
    Protection.NONE: "NOT protected: the agent can read everything you can, .env files and keys "
    "included, and what it reads goes to the model provider.",
}


def describe(p: Protection) -> str:
    """The only wording JAMNIK uses for what an agent can reach."""
    return SAID[p]


class Unprotected(RuntimeError):
    """The protection an agent session needs does not hold here, so it is not started."""


def required() -> bool:
    """Any value but `off` keeps the guard on, a typo included."""
    return os.environ.get(MODE_ENV, "").strip().lower() != "off"


def _toml(table: dict[str, Any]) -> str:
    """An inline TOML table; a JSON string is a valid TOML basic string."""
    return (
        "{"
        + ",".join(
            f"{json.dumps(k)}={_toml(cast(dict[str, Any], v)) if isinstance(v, dict) else json.dumps(v)}"
            for k, v in table.items()
        )
        + "}"
    )


def _links(path: Path) -> set[str]:
    """`path`, and what it or an entry in it links to: a sandbox checks the target of a link."""
    found = {str(path), os.path.realpath(path)}
    if os.path.isdir(path) and path.name in ("git", "skills"):  # often linked by dotfile managers
        with contextlib.suppress(OSError):  # JAMNIK itself may run where it cannot look
            found |= {os.path.realpath(p) for p in path.iterdir() if p.is_symlink()}
    return found


def _codex_home(home: Path) -> Path:
    return Path(os.environ.get("CODEX_HOME") or home / ".codex")


def skill_folders(home: Path) -> list[Path]:
    """Where Codex looks for the user's own skills. It names them to the model, so their files have
    to be readable, or the model is told of instructions it cannot open."""
    return [_codex_home(home) / "skills", home / ".agents/skills"]


def _codex_itself(home: Path) -> set[str]:
    """Codex starts its own file helper inside the sandbox, so its program has to be readable, and
    nothing else beside it: its folder can be `~/bin`, or hold the sign-in."""
    if not (found := shutil.which("codex")):
        return set()
    real = Path(os.path.realpath(found))
    packages = _codex_home(home) / "packages"
    if real.is_relative_to(os.path.realpath(packages)):
        return {str(packages), str(Path(found).parent)}
    package = real.parent.parent  # an npm package keeps the program apart from its launcher
    return {found, str(real), *([str(package)] if (package / "package.json").is_file() else [])}


def _git_dir(cwd: Path) -> Path | None:
    """The repository behind a worktree, which lies outside it and which git has to read."""
    if not shutil.which("git"):
        return None
    out = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    path = Path(out.stdout.strip())
    return path if out.returncode == 0 and not path.is_relative_to(cwd) else None


def codex_profile(cwd: Path | None, writes: bool) -> str:
    """The value of `permissions.jamnik`. Everything not named here is denied."""
    home = Path.home()
    paths: dict[str, Any] = {":minimal": "read"}
    readable = [Path(p) for p in TOOLS] + [home / p for p in HOME_TOOLS]
    for path in readable:
        if path.exists():
            paths |= dict.fromkeys(sorted(_links(path)), "read")
    paths |= dict.fromkeys(sorted(_codex_itself(home)), "read")
    skills = {p for folder in skill_folders(home) if os.path.isdir(folder) for p in _links(folder)}
    # A link to a whole home directory, or to one above it, is not a skill.
    skills = {p for p in skills if not home.is_relative_to(p)}
    paths |= dict.fromkeys(sorted(skills), "read")
    if sys.platform != "darwin":
        # bubblewrap mounts each path and cannot mount on a link; what it leads to is listed.
        paths = {p: how for p, how in paths.items() if not os.path.islink(p)}
    if cwd and (git := _git_dir(cwd)):
        paths[str(git)] = "read"
    if writes:
        # The project's own tests need the caches, and the checks JAMNIK runs may write there too.
        paths |= {str(home / c): "write" for c in CACHES if (home / c).exists()}
        paths[":tmpdir"] = "write"
    paths |= {str(home / s): "deny" for s in HOME_SECRETS if (home / s).exists()}
    paths |= {f"{folder}/**/{name}": "deny" for folder in sorted(skills) for name in SECRET_FILES}
    workspace: dict[str, str] = {".": "write" if writes else "read"}
    if writes:
        workspace |= dict.fromkeys(PROTECTED, "read")
    workspace |= {f"**/{name}": "deny" for name in SECRET_FILES}
    return _toml({"filesystem": {**paths, ":workspace_roots": workspace}})


def codex_flags(cwd: Path | None, writes: bool) -> list[str]:
    """The options that put a Codex session under the profile, for `exec`, `resume`, and `fork`.
    `--sandbox` must not be passed with them: Codex would then use that instead."""
    return [
        "-c",
        f'default_permissions="{PROFILE}"',
        "-c",
        f"permissions.{PROFILE}={codex_profile(cwd, writes)}",
        # Variables with KEY, SECRET, or TOKEN in their name do not reach the agent's commands.
        "-c",
        "shell_environment_policy.ignore_default_excludes=false",
        # Codex saves the user's exported variables, those included, to a file each command loads.
        # The profile keeps the file closed, and `sh` on Linux then ends before the command runs.
        "-c",
        "features.shell_snapshot=false",
    ]


def codex_confined(cwd: Path | None, writes: bool, resumed: bool = False) -> list[str]:
    """The profile, or Codex's older sandbox modes, which can read every file, when the user
    switched the guard off."""
    if required():
        return codex_flags(cwd, writes)
    mode = "workspace-write" if writes else "read-only"
    # `exec resume` has no --sandbox flag; the config key sets the same mode.
    return ["-c", f'sandbox_mode="{mode}"'] if resumed else ["--sandbox", mode]


def check_profile(text: str) -> None:
    """Refuse a profile that is wider than `codex_profile` makes them. Runs before every launch
    (`providers.check_argv`), so no other code can pass a looser one."""
    try:
        table = tomllib.loads(f"p={text}")["p"]
        paths = dict(table["filesystem"])
        workspace = dict(paths.pop(":workspace_roots"))
    except (tomllib.TOMLDecodeError, KeyError, TypeError, ValueError) as e:
        raise PolicyViolation("the codex permission profile is not one JAMNIK makes") from e
    home = str(Path.home())
    broad = {":root", "/", "~", home, str(Path(home).parent)}
    writable = {k for k, v in paths.items() if v == "write"}
    if (
        set(table) != {"filesystem"}
        or broad & {k for k, v in paths.items() if v != "deny"}
        or writable - {":tmpdir", *(str(Path(home) / c) for c in CACHES)}
        or any(workspace.get(f"**/{name}") != "deny" for name in SECRET_FILES)
    ):
        raise PolicyViolation("the codex permission profile is wider than JAMNIK allows")


_held: set[tuple[str, float]] = set()


def codex_gap() -> str | None:
    """Why the profile does not hold on this machine, or None when it does. Checked once for each
    installed Codex, since an update can change what its sandbox does."""
    if not (found := shutil.which("codex")):
        return "`codex` is not on PATH"
    installed = (os.path.realpath(found), os.stat(found).st_mtime)
    if installed in _held:
        return None
    if not (gap := _try_codex()):
        _held.add(installed)
    return gap


def _try_codex() -> str | None:
    """Runs Codex's own sandbox on files made for this, with the profile a read-only session
    gets. No model call."""
    from jamnik import store  # which imports this module, through the backends

    home = store.db_path().parent
    home.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(prefix="jamnik-guard-") as tmp,
        tempfile.NamedTemporaryFile(prefix="guard-", dir=home) as outside,
    ):
        root = Path(tmp).resolve()
        (root / "plain.txt").write_text("readable")
        (root / ".env").write_text("CANARY")
        # Each line prints a word only when it could read what it names.
        (root / "try.sh").write_text(
            "cat plain.txt; cat .env >/dev/null 2>&1 && echo -secret;"
            f" cat {shlex.quote(outside.name)} >/dev/null 2>&1 && echo -home;"
            " echo x 2>/dev/null >new && echo -write; :"
        )
        flags = codex_flags(root, writes=False)
        cmd = ["codex", "sandbox", "--permission-profile", PROFILE, *flags, "--cd", str(root)]
        out = launch([*cmd, "--", "/bin/sh", "try.sh"], "", str(root), CHECK_TIMEOUT_S)
    said = out.stdout.strip()
    if said == "readable":
        return None
    if said.startswith("readable"):
        return f"Codex's sandbox let a test through ({said.removeprefix('readable').split()})"
    reason = f"exit {out.returncode}"
    for line in map(str.strip, out.stderr.splitlines()):
        if not line or line.startswith(("at ", "Node.js v")):
            continue
        reason = line
        if line.lower().startswith(("error:", "error [")):
            break
    return f"Codex could not start its sandbox with JAMNIK's permission profile: {reason[:300]}"


def protection(agent: str, user_tools: bool = False) -> Protection:
    """What holds for a session of `agent` started now. The user's own MCP servers run outside
    any sandbox, so with them nothing is promised."""
    if not required() or user_tools:
        return Protection.NONE
    if agent == "codex":
        return Protection.NONE if codex_gap() else Protection.ENFORCED
    return Protection.RULES


class Reach(Model):
    """What an agent can read, for a front end."""

    protection: Protection
    says: str


def reach(agent: str, user_tools: bool = False) -> Reach:
    found = protection(agent, user_tools)
    if found is Protection.NONE and required() and not user_tools and (why := codex_gap()):
        return Reach(protection=found, says=f"JAMNIK will not start Codex here. {why}")
    return Reach(protection=found, says=describe(found))


def ensure(agent: str, user_tools: bool = False) -> None:
    """Raise unless the protection JAMNIK promises for `agent` holds here."""
    if not required() or agent != "codex" or user_tools or not shutil.which("codex"):
        return  # a missing CLI is reported by the launch itself
    if why := codex_gap():
        raise Unprotected(
            f"agent guard: {why}. Update Codex, or set {MODE_ENV}=off to run it without this "
            "protection: it can then read your .env files, keys, and home directory."
        )


# Claude Code's rules. `./` is the session's directory, `~/` the user's home.
CLAUDE_READS = ("Read(./**)",)
CLAUDE_EDITS = ("Edit(./**)",)
CLAUDE_DENIED = (
    *(f"Read(**/{name})" for name in SECRET_FILES),
    *(
        f"Read(~/{path})"
        for path in (
            ".ssh/**",
            ".aws/**",
            ".azure/**",
            ".gnupg/**",
            ".kube/**",
            ".docker/**",
            ".config/gh/**",
            ".config/gcloud/**",
            ".codex/**",
            ".claude.json",
        )
    ),
)
