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


def _targets(repo: Repo, name: str) -> set[str]:
    return set(MAKE_TARGET.findall(repo.text(name) or ""))


def _scripts(repo: Repo) -> set[str]:
    try:
        return set(json.loads(repo.text("package.json") or "{}").get("scripts", {}))
    except (json.JSONDecodeError, AttributeError):
        return set()


def _command_exists(repo: Repo, command: str) -> bool:
    if any(c.command == command for c in repo.commands):
        return True
    words = command.split()
    if words[0] in ("make", "just"):
        name = "Makefile" if words[0] == "make" else "justfile"
        return len(words) > 1 and words[1] in _targets(repo, name)
    rest = words[2:] if words[1:2] == ["run"] else words[1:]
    return bool(rest) and rest[0] in _scripts(repo)


def exists(repo: Repo, ref: str) -> bool:
    kind, _, value = ref.partition(":")
    if kind == "path":
        prefix = value.rstrip("/") + "/"
        return repo.exists(value) or any(f.startswith(prefix) for f in repo.files)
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
