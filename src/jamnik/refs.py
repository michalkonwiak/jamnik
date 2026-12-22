"""Things a piece of text says about the repository that can be checked: a path, a command the
repository defines, an identifier in its code.

A reference is a string `kind:value` (`path:src/shop/cart.py`, `command:make test`,
`symbol:apply_discount`). `mentioned` finds candidate references in text; `exists` checks one
against the repository as it is now. Memory records the references a fact made when it was
learned, and the fact goes stale when one of them disappears; `doctor` reports agent docs that
name what the repository no longer has.
"""

from __future__ import annotations

import json
import re

from jamnik.repo import Repo

CODE = re.compile(r"`([^`\n]{2,120})`")
PATH = re.compile(
    r"(?<![\w/.:-])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z]{1,5}|[\w-]+\.(?:py|ts|tsx|js|jsx|mjs|md|toml"
    r"|json|ya?ml|rs|go|sql)|Makefile|justfile|Dockerfile)(?![\w/])"
)
IDENTIFIER = re.compile(r"^(?:[A-Za-z_][\w]*\.)*([A-Za-z_]\w{3,})(?:\(\))?$")
MAKE_TARGET = re.compile(r"^([A-Za-z][\w-]*)\s*:(?!=)", re.MULTILINE)
RUNNERS = ("make", "just", "npm", "pnpm", "yarn")


def _looks_like_code(name: str) -> bool:
    """`apply_discount`, `CartService`, `formatMoney`: not an ordinary word like `true`."""
    return "_" in name.strip("_") or any(c.isupper() for c in name[1:])


def mentioned(text: str, symbols: bool = True) -> list[str]:
    """Candidate references in `text`, in order, without duplicates."""
    found: list[str] = []
    for code in CODE.findall(text):
        words = code.split()
        if words and words[0] in RUNNERS:
            found.append(f"command:{' '.join(words)}")
        elif (
            symbols
            and len(words) == 1
            and (m := IDENTIFIER.match(code))
            and _looks_like_code(m.group(1))
        ):
            found.append(f"symbol:{m.group(1)}")
    found += [f"path:{p}" for p in PATH.findall(text) if "://" not in p]
    return list(dict.fromkeys(found))


# npm commands that are not package scripts (`npm install`, `npm ci`). `npm <other>` fails unless
# it names a script; pnpm and yarn also run a dependency's binary, which needs `node_modules` to
# check, so their shorthand is never reported.
NPM_BUILTINS = frozenset(
    "access adduser audit bugs cache ci completion config create dedupe deprecate diff "  # noqa: SIM905
    "dist-tag docs doctor edit exec explain explore fund help hook init install i "
    "install-ci-test install-test it link ln login logout ls list org outdated owner pack "
    "ping pkg prefix profile prune publish query rebuild repo restart root run run-script "
    "sbom search shrinkwrap star stars start stop team test t token uninstall remove rm un "
    "unpublish unstar update up version view info show whoami x".split()
)


def _targets(repo: Repo, name: str) -> set[str]:
    return set(MAKE_TARGET.findall(repo.text(name) or ""))


def _scripts(repo: Repo) -> set[str]:
    """Scripts of every package in the repository: docs often say `pnpm test` meaning the
    package they describe, not the root."""
    found: set[str] = set()
    for name in ("package.json", *(f for f in repo.files if f.endswith("/package.json"))):
        try:
            found |= set(json.loads(repo.text(name) or "{}").get("scripts", {}))
        except (json.JSONDecodeError, AttributeError):
            continue
    return found


def _command_exists(repo: Repo, command: str) -> bool:
    """False only when the command certainly fails: a make or just target, or an npm script, that
    no file in the repository defines."""
    if any(c.command == command for c in repo.commands):
        return True
    words = command.split()
    if words[0] in ("make", "just"):
        name = "Makefile" if words[0] == "make" else "justfile"
        return len(words) < 2 or words[1].startswith("-") or words[1] in _targets(repo, name)
    explicit = words[1:2] in (["run"], ["run-script"])
    rest = words[2:] if explicit else words[1:]
    if not rest or rest[0].startswith("-") or rest[0] in _scripts(repo):
        return True
    return not explicit and (words[0] != "npm" or rest[0] in NPM_BUILTINS)


def _has_path(repo: Repo, value: str) -> bool:
    """A file or directory, named from the root or from any directory below it: docs say `ir.py`
    for `src/jamnik/ir.py` and `src-tauri/tauri.conf.json` inside the desktop package."""
    value = value.strip("/")
    if repo.exists(value):
        return True
    as_file, as_dir = "/" + value, "/" + value + "/"
    return any(
        f == value or f.endswith(as_file) or f.startswith(value + "/") or as_dir in f
        for f in repo.files
    )


def exists(repo: Repo, ref: str) -> bool:
    kind, _, value = ref.partition(":")
    if kind == "path":
        return _has_path(repo, value)
    if kind == "command":
        return _command_exists(repo, value)
    if kind == "symbol":
        return value in repo.code_words
    return False


def describe(ref: str) -> str:
    kind, _, value = ref.partition(":")
    return {"path": "the file", "command": "the command", "symbol": "the identifier"}.get(
        kind, kind
    ) + f" `{value}`"
