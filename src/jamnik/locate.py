"""Where in the code a request is probably about: files, and the functions in them by line range.

Each function, method, and class header is a small document (its path, its name, its body), ranked
by BM25 against the words of the request. Nothing is indexed ahead or stored: only files that hold
a word of the request are taken apart. `evals/pointer_eval.py` measures it against real fixes
(ADR 0033).
"""

from __future__ import annotations

import ast
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from jamnik.repo import IDENTIFIER, LANG, SYMBOL, Repo, is_test, query_terms, terms

FILES = 6
SYMBOLS = 14
SIDE_DIRS = re.compile(r"(^|/)(docs?|examples?|fixtures|vendor|migrations|testdata)/")
_TICKED = re.compile(r"`(?:[\w.]*\.)?(\w+)(?:\(\))?`")
K1, B = 1.2, 0.75
NAME_WEIGHT = 3
IDENTIFIER_BONUS = 0.3


_CALL = re.compile(r"\b([A-Za-z_]\w+)\(")
CALLERS = 6
CALLED = 4


@dataclass(frozen=True)
class Part:
    path: str
    name: str  # "Response.set_data"; empty for a file without symbols
    first: int
    last: int
    text: str

    @property
    def label(self) -> str:
        return f"{self.name} :{self.first}-{self.last}"


@dataclass(frozen=True)
class Place:
    path: str
    symbols: tuple[str, ...]
    words: tuple[str, ...]  # the words of the request found there


def parts(path: str, text: str) -> list[Part]:
    lines = text.splitlines()
    if path.endswith(".py"):
        try:
            return _python(path, ast.parse(text), lines, "")
        except (SyntaxError, ValueError):
            return [Part(path, "", 1, len(lines), text)]
    starts = [(text.count("\n", 0, m.start(1)) + 1, m.group(1)) for m in SYMBOL.finditer(text)]
    if not starts:
        return [Part(path, "", 1, len(lines), text)]
    ends = [line - 1 for line, _ in starts[1:]] + [len(lines)]
    return [
        Part(path, name, first, max(first, last), "\n".join(lines[first - 1 : last]))
        for (first, name), last in zip(starts, ends, strict=True)
    ]


def _python(path: str, node: ast.AST, lines: list[str], inside: str) -> list[Part]:
    out: list[Part] = []
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        first = min([child.lineno, *(d.lineno for d in child.decorator_list)])
        last = child.end_lineno or child.lineno
        name = inside + child.name
        inner: list[Part] = []
        if isinstance(child, ast.ClassDef):
            inner = _python(path, child, lines, name + ".")
            last = min([p.first - 1 for p in inner], default=last)
        out.append(Part(path, name, first, last, "\n".join(lines[first - 1 : last])))
        out += inner
    return out


def find(repo: Repo, request: str, files: int = FILES, symbols: int = SYMBOLS) -> list[Place]:
    query = set(query_terms(request))
    names = set(IDENTIFIER.findall(request)) | set(_TICKED.findall(request))
    if not query and not names:
        return []
    about_tests = bool(re.search(r"\btest", request, re.IGNORECASE))
    # Folding plurals changes only the end of a word, so its start is enough to rule a file out.
    needles = [t[:-1] if len(t) > 3 else t for t in query] + [n.lower() for n in names]
    found: list[tuple[Part, Counter[str]]] = []
    count = 0
    length = 0
    for path in repo.files:
        if Path(path).suffix not in LANG or SIDE_DIRS.search(path):
            continue
        if is_test(path) and not about_tests:
            continue
        text = repo.text(path)
        if not text:
            continue
        low = (path + "\n" + text).lower()
        if not any(n in low for n in needles):
            # Its size still counts toward the usual size of a function.
            count += 1 + text.count("\n    def ") + text.count("\ndef ")
            length += len(text)
            continue
        for part in parts(path, text):
            count += 1
            length += len(part.text)
            words = terms(path) + terms(part.name) * NAME_WEIGHT + terms(part.text)
            held = Counter(w for w in words if w in query)
            if held or any(n in part.text for n in names):
                found.append((part, held))
    if not found:
        return []
    df = Counter(t for _, held in found for t in held)
    idf = {t: math.log(1 + (count - n + 0.5) / (n + 0.5)) for t, n in df.items()}
    usual = length / count or 1
    scores = [
        sum(
            idf[t] * n * (K1 + 1) / (n + K1 * (1 - B + B * len(part.text) / usual))
            for t, n in held.items()
        )
        for part, held in found
    ]
    best = max(scores) or 1.0
    exact = [re.compile(rf"\b{re.escape(n)}\b") for n in names]
    ranked = sorted(
        (
            (score / best + IDENTIFIER_BONUS * sum(bool(e.search(p.text)) for e in exact), p, held)
            for score, (p, held) in zip(scores, found, strict=True)
        ),
        key=lambda r: (-r[0], r[1].path, r[1].first),
    )
    listed: dict[str, None] = {}
    for _, part, _ in ranked:
        if len(listed) < files:
            listed.setdefault(part.path)
    shown = [r for r in ranked if r[1].path in listed][:symbols]
    out: list[Place] = []
    for path in listed:
        here = [(p, held) for _, p, held in shown if p.path == path]
        words = Counter[str]()
        for held in (held for _, p, held in ranked if p.path == path):
            words.update(held.keys())
        out.append(
            Place(
                path,
                tuple(p.label for p, _ in here if p.name),
                tuple(sorted(words, key=lambda w: (-idf[w], w))),
            )
        )
    return out


def called(repo: Repo, places: list[Place]) -> list[Place]:
    """The project's own functions and classes that the best of `places` call and that are not
    among them. A change has to fit what these do, and the request rarely names them. A name
    defined in more than one place is left out: which one is called is not known."""
    shown: dict[str, list[tuple[int, int]]] = {}
    calls = Counter[str]()
    texts = {p.path: (repo.text(p.path) or "").splitlines() for p in places}
    labels = [(p.path, label) for p in places for label in p.symbols]
    for path, label in labels:
        first, last = map(int, label.rsplit(":", 1)[1].split("-"))
        shown.setdefault(path, []).append((first, last))
    for rank, (path, _) in enumerate(labels[:CALLERS]):
        first, last = shown[path][sum(p == path for p, _ in labels[:rank])]
        for name in set(_CALL.findall("\n".join(texts[path][first - 1 : last]))):
            calls[name] += 1 / (1 + rank)  # pyright: ignore[reportArgumentType]
    at: dict[str, list[str]] = {}
    for path in repo.files:
        if Path(path).suffix in LANG and not SIDE_DIRS.search(path) and not is_test(path):
            for name in {m[1] for m in SYMBOL.finditer(repo.text(path) or "")} & calls.keys():
                at.setdefault(name, []).append(path)
    found: dict[str, list[str]] = {}
    count = 0
    for name, _ in calls.most_common():
        if count == CALLED:
            break
        if len(paths := at.get(name, [])) != 1:
            continue
        path = paths[0]
        here = [p for p in parts(path, repo.text(path) or "") if p.name.rsplit(".", 1)[-1] == name]
        if len(here) != 1 or any(a <= here[0].first <= b for a, b in shown.get(path, [])):
            continue
        found.setdefault(path, []).append(here[0].label)
        count += 1
    return [Place(path, tuple(labels), ()) for path, labels in found.items()]
