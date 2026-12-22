"""What JAMNIK knows about a repository: files, symbols, commands, docs, git state.

Every derived claim becomes a Fact with the file (and line, where there is one) it came
from, so a reader can check it. Secret-looking files are never read.
"""

from __future__ import annotations

import ast
import json
import math
import os
import re
import subprocess
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from jamnik import store
from jamnik.ir import Fact

MAX_FILES = 6000
# Outside git, stop walking here; `_within_cap` then picks MAX_FILES from what was found.
WALK_LIMIT = 60_000
MAX_BYTES = 200_000
OUTLINE_FORMAT = 2
AGENT_DOCS = (
    "AGENTS.md",
    "CLAUDE.md",
    ".cursorrules",
    ".github/copilot-instructions.md",
    "CONTRIBUTING.md",
)
DOC_SUFFIXES = (".md", ".mdx", ".rst", ".txt", ".adoc")
NOT_DOCS = re.compile(r"(?:^|/)(?:LICEN[CS]E|COPYING|CHANGELOG|CHANGES|HISTORY|NOTICE)[^/]*$", re.I)
MAX_DOC_FILES = 400
SECTION_CHARS = 1500
SECRET = re.compile(
    r"(^|/)("
    r"\.env(\..*)?|\.envrc|\.npmrc|\.netrc|\.pypirc|\.pgpass|\.htpasswd|\.dockercfg|kubeconfig"
    r"|id_(rsa|dsa|ecdsa|ed25519)(\.pub)?"
    r"|[^/]*\.(pem|key|p12|pfx|keystore|jks|tfvars|tfstate)(\.[^/]*)?"
    r"|([^/]*[._-])?(secrets?|credentials?)([._-][^/]*)?"
    r")$",
    re.IGNORECASE,
)
# JAMNIK's own git calls. A repository's local `.git/config` can name commands that git runs
# by itself; these options switch off the ones JAMNIK's read and checkpoint calls would trigger:
# the fsmonitor daemon, hooks (post-checkout on `worktree add`, pre-commit on a run's commit),
# and external diff and textconv drivers. See docs/SECURITY-MODEL.md.
GIT = (
    *("git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"),
    *("-c", "core.quotePath=false"),  # a name with a letter outside ASCII reads as it is
)
# The user's own git settings can color a diff or name its sides otherwise. JAMNIK reads diffs.
DIFF_PLAIN = ("--no-color", "--src-prefix=a/", "--dst-prefix=b/")
DIFF_SAFE = ("--no-ext-diff", "--no-textconv", *DIFF_PLAIN)


def git_argv(*args: str) -> list[str]:
    """`git <args>` with JAMNIK's hardening; `diff` also skips external and textconv drivers."""
    if "diff" in args[:2]:  # an option of git itself may stand before it
        at = args.index("diff") + 1
        return [*GIT, *args[:at], *DIFF_SAFE, *args[at:]]
    return [*GIT, *args]


SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    "target",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    "vendor",
    ".jamnik",
}
LANG = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".swift": "Swift",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".sql": "SQL",
    ".sh": "Shell",
}
SYMBOL = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:pub(?:\(crate\))?\s+)?(?:async\s+)?"
    r"(?:def|class|function|fn|func|interface|type|struct|enum|trait|const|let)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
_UP, _LO = "A-ZĄĆĘŁŃÓŚŹŻ", "a-ząćęłńóśźż"
WORD = re.compile(rf"[{_UP}]?[{_LO}]+|[{_UP}]+(?![{_LO}])|\d+")
STOP = {
    "the",
    "and",
    "for",
    "with",
    "this",
    "that",
    "from",
    "into",
    "src",
    "lib",
    "test",
    "tests",
    "index",
    "main",
    "init",
    "def",
    "class",
    "py",
    "ts",
    "js",
    "md",
}


# Words that carry the grammar of a request, not its subject. They stay in the index, where they
# are parts of identifiers, but a query made of them ("can", "is", "not", "to") matches files at
# random: a question about a screen once got four backend tests as its context.
FUNCTION_WORDS = frozenset(
    [
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "am",
        "do",
        "does",
        "did",
        "doing",
        "done",
        "can",
        "could",
        "will",
        "would",
        "should",
        "shall",
        "may",
        "might",
        "must",
        "has",
        "have",
        "had",
        "not",
        "no",
        "yes",
        "if",
        "else",
        "then",
        "than",
        "so",
        "but",
        "or",
        "as",
        "at",
        "by",
        "in",
        "on",
        "of",
        "off",
        "to",
        "up",
        "out",
        "it",
        "its",
        "he",
        "she",
        "we",
        "you",
        "they",
        "me",
        "my",
        "your",
        "our",
        "us",
        "them",
        "their",
        "there",
        "here",
        "these",
        "those",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "all",
        "any",
        "some",
        "each",
        "every",
        "both",
        "more",
        "most",
        "less",
        "very",
        "too",
        "also",
        "just",
        "only",
        "about",
        "again",
        "please",
        "ok",
        "okay",
        "thanks",
        "want",
        "need",
        "like",
        "let",
        "lets",
        "make",
        "makes",
        "made",
        "get",
        "gets",
        "give",
        "good",
        "better",
        "best",
        "bad",
        "nice",
        "look",
        "looks",
        "thing",
        "things",
        "something",
        "anything",
        "everything",
        "czy",
        "co",
        "jak",
        "jaki",
        "jaka",
        "jakie",
        "ktory",
        "ktora",
        "ktore",
        "ktos",
        "kto",
        "gdzie",
        "kiedy",
        "dlaczego",
        "ile",
        "jest",
        "sa",
        "byc",
        "bylo",
        "ma",
        "maja",
        "mam",
        "moze",
        "mozna",
        "mozesz",
        "nie",
        "tak",
        "ale",
        "albo",
        "lub",
        "oraz",
        "bo",
        "by",
        "zeby",
        "aby",
        "gdy",
        "jesli",
        "to",
        "ten",
        "ta",
        "te",
        "tego",
        "tej",
        "tym",
        "tych",
        "tu",
        "tam",
        "na",
        "do",
        "od",
        "za",
        "ze",
        "po",
        "pod",
        "nad",
        "przez",
        "przy",
        "dla",
        "bez",
        "o",
        "w",
        "z",
        "i",
        "a",
        "u",
        "sie",
        "mi",
        "mnie",
        "juz",
        "jeszcze",
        "tylko",
        "tez",
        "bardzo",
        "prosze",
        "zrob",
        "lepiej",
        "lepszy",
        "dobry",
        "dobre",
        "cos",
        "nic",
        "wszystko",
    ]
)


def terms(text: str, skip: frozenset[str] = frozenset()) -> list[str]:
    """Identifier-aware tokens: `getUserById` and `get_user_by_id` both give get/user/by/id."""
    return [
        _stem(t)
        for w in WORD.findall(text)
        if len(t := w.lower()) > 1 and t not in STOP and t.translate(_FOLD) not in skip
    ]


# Polish word stems (diacritics folded) and the English identifier words they usually mean in
# code. Lexical search cannot see that "rabaty" is about `apply_discount`; this table can.
# Keep entries to common software and business vocabulary, not one repo's names, and keep
# stems from being prefixes of English words ("dat" would fire on "database").
GLOSSARY: tuple[tuple[str, str], ...] = (
    ("rabat", "discount"),
    ("znizk", "discount"),
    ("promocj", "promotion discount"),
    ("kupon", "coupon"),
    ("dostaw", "shipping delivery"),
    ("wysyl", "shipping"),
    ("przesyl", "shipping"),
    ("darmow", "free"),
    ("haslo", "password"),
    ("hasla", "password"),
    ("hasel", "password"),
    ("hashow", "hash"),
    ("zamowie", "order"),
    ("zamowi", "order"),
    ("koszyk", "cart"),
    ("pozycj", "item"),
    ("produkt", "product"),
    ("ilosc", "quantity"),
    ("cena", "price"),
    ("ceny", "price"),
    ("cene", "price"),
    ("kwot", "amount"),
    ("suma", "total"),
    ("sumy", "total"),
    ("lacznie", "total"),
    ("podat", "tax"),
    ("zaokragl", "round"),
    ("walut", "currency"),
    ("oplat", "fee"),
    ("platnos", "payment"),
    ("faktur", "invoice"),
    ("zwrot", "refund"),
    ("klient", "customer"),
    ("uzytkown", "user"),
    ("konto", "account"),
    ("konta", "account"),
    ("logow", "login"),
    ("loguj", "login"),
    ("rejestr", "register"),
    ("uprawnie", "permission"),
    ("sesj", "session"),
    ("rezerw", "booking reservation"),
    ("wynaj", "rental"),
    ("najem", "rental"),
    ("subskrypc", "subscription"),
    ("abonament", "subscription plan"),
    ("magazyn", "inventory stock"),
    ("powiadom", "notification"),
    ("wiadomos", "message"),
    ("raport", "report"),
    ("wyszuk", "search"),
    ("szyfr", "encrypt"),
    ("okres", "period"),
    ("miesiac", "month"),
    ("dzien", "day"),
    ("dni", "day"),
)
_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")
# Verb prefixes that turn "rezerwować" into "zarezerwować" or "logować" into "zalogować".
_VERB_PREFIXES = ("prze", "roz", "za", "wy", "po", "do", "od", "na")
IDENTIFIER = re.compile(r"\b(?:[a-z][a-z0-9]*_[a-z0-9_]+|[a-z]+[A-Z][A-Za-z0-9]*)\b")


def query_terms(text: str) -> list[str]:
    """What `text` is about: its terms without function words, plus the English words that its
    Polish words usually mean in code."""
    out = terms(text, FUNCTION_WORDS)
    for word in WORD.findall(text.lower()):
        folded = word.translate(_FOLD)
        forms = [folded] + [folded[len(p) :] for p in _VERB_PREFIXES if folded.startswith(p)]
        for stem, english in GLOSSARY:
            if any(f.startswith(stem) for f in forms):
                out += terms(english)
    return out


def _stem(word: str) -> str:
    """Fold English plurals so `totals` matches `total`. Other inflection is left alone."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


@dataclass(frozen=True)
class CommandFact:
    role: str
    command: str
    source: str


@dataclass(frozen=True)
class DocSection:
    """One heading and the prose under it, from a project doc such as docs/domain.md."""

    path: str
    line: int
    heading: str
    body: str | None


@dataclass
class Repo:
    root: Path
    files: list[str]
    commands: list[CommandFact]
    agent_docs: dict[str, str]
    is_git: bool
    # False when the scan stopped at MAX_FILES: whole-repository answers (test selection)
    # are then unknowable.
    complete: bool = True
    _outline_cache: dict[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])
    _import_cache: dict[str, frozenset[str]] = field(default_factory=dict[str, frozenset[str]])

    @property
    def languages(self) -> list[tuple[str, int]]:
        counts = Counter(LANG[s] for f in self.files if (s := Path(f).suffix) in LANG)
        return counts.most_common(4)

    def command(self, role: str) -> CommandFact | None:
        return next((c for c in self.commands if c.role == role), None)

    def text(self, path: str) -> str | None:
        """Contents of a listed file. Unlisted paths (secrets, links leaving the repo) read as None."""
        if not self.exists(path):
            return None
        p = self.root / path
        try:
            if p.stat().st_size > MAX_BYTES:
                return None
            return p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            return None

    def outline(self, path: str) -> tuple[str, ...]:
        if path not in self._outline_cache:
            self._outline_cache[path] = _outline(path, self.text(path) or "")
        return self._outline_cache[path]

    @cached_property
    def _index(self) -> _Bm25:
        self._load_outlines()
        docs = [terms(f) * 3 + terms(" ".join(self.outline(f))) for f in self.files]
        return _Bm25(docs)

    def _load_outlines(self) -> None:
        """Fill the outline cache from SQLite, re-parsing only files whose size or mtime changed."""
        cached = store.outlines(self.root)
        fresh: dict[str, tuple[str, tuple[str, ...]]] = {}
        for path in self.files:
            try:
                st = (self.root / path).stat()
            except OSError:
                continue
            stamp = f"{OUTLINE_FORMAT}:{st.st_size}:{st.st_mtime_ns}"
            hit = cached.get(path)
            if hit and hit[0] == stamp:
                self._outline_cache[path] = hit[1]
            else:
                fresh[path] = (stamp, self.outline(path))
        if fresh:
            store.save_outlines(self.root, fresh)

    def search(self, query: str, k: int = 8) -> list[tuple[str, float]]:
        """Files ranked by BM25 over paths and outlines. A file whose text contains an exact
        identifier from the request (`nights_count`, `changePlan`) ranks above every file that
        does not: an identifier names the code to change even when no outline shows it."""
        scores = self._index.score(query_terms(query))
        idents = [re.compile(rf"\b{re.escape(i)}\b") for i in set(IDENTIFIER.findall(query))]
        if idents:
            bonus = max(scores, default=0.0) + 1.0
            for i, path in enumerate(self.files):
                text = self.text(path) or ""
                scores[i] += bonus * sum(bool(p.search(text)) for p in idents)
        ranked = sorted(
            ((self.files[i], s) for i, s in enumerate(scores) if s > 0), key=lambda x: -x[1]
        )
        return ranked[:k]

    @cached_property
    def doc_sections(self) -> list[DocSection]:
        """Sections of the project's prose docs. Agent docs are excluded: they are read whole."""
        docs = [
            f
            for f in self.files
            if f.lower().endswith(DOC_SUFFIXES)
            and f not in self.agent_docs
            and not NOT_DOCS.search(f)
        ]
        docs.sort(key=lambda f: (f.count("/"), f))
        out: list[DocSection] = []
        for path in docs[:MAX_DOC_FILES]:
            out += _sections(path, self.text(path) or "")
        return out

    @cached_property
    def _doc_index(self) -> _Bm25:
        return _Bm25([terms(s.heading) * 2 + terms(s.body or "") for s in self.doc_sections])

    def doc_search(self, query: str, matched_only: bool = False) -> list[DocSection]:
        """Every doc section, those matching the request first. The query is widened with the
        symbols of the best-matching code files, so a Polish request about `order_total_cents`
        still ranks an English section about shipping first. Sections with no match follow in
        document order: lexical matching cannot tell that "dłuższe wynajmy" means long rentals."""
        q = query_terms(query)
        for path, _ in self.search(query, k=3):
            if not path.lower().endswith(DOC_SUFFIXES):
                q += terms(" ".join(self.outline(path)))
        scores = self._doc_index.score(q)
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
        return [self.doc_sections[i] for i in order if scores[i] > 0 or not matched_only]

    @cached_property
    def test_files(self) -> list[str]:
        return [f for f in self.files if is_test(f)]

    @cached_property
    def _test_texts(self) -> dict[str, str]:
        return {t: self.text(t) or "" for t in self.test_files}

    @cached_property
    def _modules(self) -> dict[str, list[str]]:
        """Every dotted-name suffix of every Python file: `src/shop/cart.py` registers
        `src.shop.cart`, `shop.cart`, and `cart`, so `import shop.cart` resolves in a src layout."""
        out: dict[str, list[str]] = {}
        for f in self.files:
            if f.endswith(".py"):
                parts = f[:-3].split("/")
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                for i in range(len(parts)):
                    out.setdefault(".".join(parts[i:]), []).append(f)
        return out

    def imports(self, path: str) -> frozenset[str]:
        """Repository files that `path` imports. Python and relative JS/TS imports only."""
        if path not in self._import_cache:
            text = self.text(path) or ""
            if path.endswith(".py"):
                found = {
                    f
                    for name in py_imports(path, text)
                    if len(hits := self._modules.get(name, [])) == 1 or "." in name
                    for f in hits
                }
            else:
                found = {
                    f for spec in _JS_IMPORT.findall(text) if (f := self._resolve_js(path, spec))
                }
            self._import_cache[path] = frozenset(found - {path})
        return self._import_cache[path]

    def _resolve_js(self, path: str, spec: str) -> str | None:
        base = os.path.normpath(os.path.join(os.path.dirname(path), spec))
        stems = [base, base.removesuffix(".js")] if base.endswith(".js") else [base]
        for stem in stems:
            for cand in (
                stem,
                *(stem + e for e in _JS_EXT),
                *(f"{stem}/index{e}" for e in _JS_EXT),
            ):
                if cand in self._file_set:
                    return cand
        return None

    def tests_for(self, path: str) -> list[str]:
        """Test files that exercise `path`: those named after it (`test_cart.py`,
        `cart.test.ts`) and those that import it, named matches first."""
        stem = Path(path).parent.name if Path(path).stem == "__init__" else Path(path).stem
        named = [t for t in self.test_files if _test_subject(t) == stem]
        # Parsing every test file is slow on large repositories, so only tests that mention
        # the file's name or one of its symbols are parsed.
        words = {stem, *_DEFINED.findall("\n".join(self.outline(path)))}
        importing = [
            t
            for t in self.test_files
            if t not in named
            and any(w in self._test_texts[t] for w in words)
            and path in self._reachable(t)
        ]
        return named + importing

    def _reachable(self, path: str) -> frozenset[str]:
        """Direct imports plus whatever re-export hubs (`index.ts`, `__init__.py`) import."""
        direct = self.imports(path)
        hubs = [f for f in direct if Path(f).stem in ("index", "__init__")]
        return direct.union(*(self.imports(h) for h in hubs))

    def exists(self, path: str) -> bool:
        return path in self._file_set

    @cached_property
    def code_words(self) -> frozenset[str]:
        """Every identifier-like word (four characters or more) in the repository's code."""
        return frozenset(
            w
            for f in self.files
            if Path(f).suffix in LANG
            for w in _CODE_WORD.findall(self.text(f) or "")
        )

    @cached_property
    def _file_set(self) -> frozenset[str]:
        return frozenset(self.files)

    def git(self, *args: str) -> str:
        if not self.is_git:
            return ""
        out = subprocess.run(
            git_argv(*args), cwd=self.root, capture_output=True, timeout=10, check=False
        )
        text = out.stdout.decode(errors="replace").replace("\r\n", "\n")
        return text.strip() if out.returncode == 0 else ""

    def history(self, paths: list[str], n: int = 5) -> list[str]:
        if not paths:
            return []
        log = self.git("log", f"-n{n}", "--format=%h %as %s", "--", *paths)
        return log.splitlines()

    def status(self, *flags: str) -> list[tuple[str, str]]:
        """What git says about each path that differs from HEAD: its two-letter state and the path
        as git names it. Raises when git cannot answer: "no changes" would then be a guess, and
        work would be left out on the strength of it."""
        if not self.is_git:
            return []
        out = subprocess.run(
            git_argv("status", "--porcelain=v1", "-z", "--no-renames", *flags),
            cwd=self.root,
            capture_output=True,
            timeout=60,
            check=False,
        )
        if out.returncode != 0:
            said = out.stderr.decode(errors="replace").strip()
            raise ValueError(f"`git status` failed in {self.root}: {said}")
        entries = out.stdout.decode(errors="replace").split("\0")
        return sorted(((e[:2], e[3:]) for e in entries if len(e) > 3), key=lambda e: e[1])

    def changed(self) -> list[str]:
        """Paths that differ from HEAD, untracked files included. A renamed file is two of them:
        the old path is gone, the new one is there."""
        return [path for _, path in self.status("--untracked-files=all")]

    def dirty(self, source: bool = False) -> list[str]:
        """The changed paths JAMNIK copies. Not: new files in dependency and build directories
        (one git already tracks there is source), repositories inside this one, and files named
        like secrets. With `source`, a source file git tracks is copied whatever its name:
        `credentials.py` is code, and a change without it would be broken."""
        return [
            path
            for state, path in self.status("--untracked-files=all")
            if not path.endswith("/")
            and (state != "??" or not set(Path(path).parts) & SKIP_DIRS)
            and (
                not SECRET.search(path) or (source and state != "??" and Path(path).suffix in LANG)
            )
        ]

    def facts(self) -> list[Fact]:
        out: list[Fact] = []
        if self.languages:
            langs = ", ".join(f"{name} ({n} files)" for name, n in self.languages)
            out.append(Fact(id="", claim=f"Languages: {langs}", source="file tree"))
        out += [
            Fact(id="", claim=f"{c.role} command: `{c.command}`", source=c.source)
            for c in self.commands
        ]
        out += [
            Fact(id="", claim=f"Agent instructions live in {p}", source=p) for p in self.agent_docs
        ]
        if dirty := self.dirty():
            shown = ", ".join(dirty[:8]) + (" ..." if len(dirty) > 8 else "")
            out.append(Fact(id="", claim=f"Uncommitted changes: {shown}", source="git status"))
        return [f.model_copy(update={"id": f"F{i}"}) for i, f in enumerate(out, 1)]


class _Bm25:
    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self.tf = [Counter(d) for d in docs]
        self.lens = [len(d) or 1 for d in docs]
        self.avg = sum(self.lens) / max(len(docs), 1)
        df = Counter(t for d in self.tf for t in d)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.k1, self.b = k1, b

    def score(self, query: list[str]) -> list[float]:
        q = set(query)
        out: list[float] = []
        for tf, length in zip(self.tf, self.lens, strict=True):
            s = 0.0
            for t in q & tf.keys():
                f = tf[t]
                s += (
                    self.idf[t]
                    * f
                    * (self.k1 + 1)
                    / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
                )
            out.append(s)
        return out


def scan(root: Path) -> Repo:
    """Scan the repository containing `root`. Inside git, that is the work tree's top level."""
    root = root.resolve()
    top = subprocess.run(
        git_argv("rev-parse", "--show-toplevel"),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if top.returncode == 0:
        root = Path(top.stdout.strip()).resolve()
    listed = subprocess.run(
        git_argv("ls-files", "-z", "--cached", "--others", "--exclude-standard"),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    is_git = listed.returncode == 0
    candidates = listed.stdout.split("\0") if is_git else _walk(root)
    named = [f for f in candidates if f and not _skipped(f)]
    files = [f for f in _within_cap(named, MAX_FILES) if _listable(root, f)]
    repo = Repo(
        root=root,
        files=sorted(files),
        commands=[],
        agent_docs={},
        is_git=is_git,
        complete=is_git and len(named) <= MAX_FILES,
    )
    repo.agent_docs = {p: t for p in AGENT_DOCS if repo.exists(p) and (t := repo.text(p))}
    repo.commands = _commands(repo)
    return repo


def _skipped(rel: str) -> bool:
    return bool(SECRET.search(rel) or set(Path(rel).parts) & SKIP_DIRS)


def _within_cap(paths: list[str], cap: int) -> list[str]:
    """At most `cap` paths. Code and docs come before assets, data, and lockfiles, and when
    code alone is over the cap every directory keeps some files: a cut in path order would
    drop whole directories late in the alphabet, often `tests/`."""
    if len(paths) <= cap:
        return paths
    primary = [p for p in paths if Path(p).suffix in LANG or p.lower().endswith(DOC_SUFFIXES)]
    if len(primary) >= cap:
        by_dir: dict[str, list[str]] = {}
        for p in sorted(primary):
            by_dir.setdefault(p.rpartition("/")[0], []).append(p)
        groups = list(by_dir.values())
        picked: list[str] = []
        for i in range(max(map(len, groups))):
            picked += [g[i] for g in groups if i < len(g)]
            if len(picked) >= cap:
                break
        return sorted(picked[:cap])
    chosen = set(primary)
    return sorted(primary + [p for p in paths if p not in chosen][: cap - len(primary)])


def _listable(root: Path, rel: str) -> bool:
    """A regular file inside the repository that is neither secret-looking nor in a skipped dir."""
    if _skipped(rel):
        return False
    p = root / rel
    try:
        return p.is_file() and p.resolve().is_relative_to(root)
    except OSError:
        return False


def _walk(root: Path) -> list[str]:
    out: list[str] = []
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        base = Path(current).relative_to(root)
        out += [(base / n).as_posix() for n in sorted(names)]
        if len(out) >= WALK_LIMIT:
            break
    return out


def _signature(args: ast.arguments) -> str:
    """Parameter names and annotations only. Default values can hold secrets, so they are left out."""
    params = [*args.posonlyargs, *args.args]
    out = [f"{a.arg}: {ast.unparse(a.annotation)}" if a.annotation else a.arg for a in params]
    if args.vararg:
        out.append(f"*{args.vararg.arg}")
    elif args.kwonlyargs:
        out.append("*")
    out += [
        f"{a.arg}: {ast.unparse(a.annotation)}" if a.annotation else a.arg for a in args.kwonlyargs
    ]
    if args.kwarg:
        out.append(f"**{args.kwarg.arg}")
    return ", ".join(out)


TEST_FILE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|spec)/|(?:^|/)test_[^/]*\.py$|_test\.(?:py|go)$|"
    r"\.(?:test|spec)\.[cm]?[jt]sx?$"
)
_JS_IMPORT = re.compile(r"""(?:from\s+|import\s*\(?\s*|require\(\s*)["'](\.{1,2}/[^"']+)["']""")
_JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs")
_CODE_WORD = re.compile(r"[A-Za-z_]\w{3,}")
# The symbol an outline line names: `def apply_discount(...) :22`, `formatMoney :6`.
_DEFINED = re.compile(
    r"^(?:(?:async\s+)?(?:def|class|function|const|interface|type|fn|func|struct|enum)\s+)?(\w{3,})",
    re.MULTILINE,
)


def is_test(path: str) -> bool:
    return Path(path).suffix in LANG and bool(TEST_FILE.search(path))


def _test_subject(path: str) -> str:
    """`tests/test_cart.py`, `cart_test.go`, and `cart.spec.ts` are all about `cart`."""
    name = Path(path).name.split(".")[0]
    return name.removeprefix("test_").removesuffix("_test")


def py_imports(path: str, text: str) -> set[str]:
    """Dotted module names a Python file imports, with relative imports made absolute."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return set()
    package = path.split("/")[:-1]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join([*base, *([node.module] if node.module else [])])
            if module:
                names.add(module)
            names |= {f"{module}.{a.name}" if module else a.name for a in node.names}
    return names


def _outline(path: str, text: str) -> tuple[str, ...]:
    if not text:
        return ()
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return ()
        out: list[str] = []
        for node in tree.body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                out.append(f"def {node.name}({_signature(node.args)}) :{node.lineno}")
            elif isinstance(node, ast.ClassDef):
                methods = [
                    n.name
                    for n in node.body
                    if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                    and not n.name.startswith("__")
                ]
                suffix = f" [{', '.join(methods)}]" if methods else ""
                out.append(f"class {node.name}{suffix} :{node.lineno}")
        return tuple(out)
    if Path(path).suffix in LANG:
        return tuple(
            f"{m.group(1)} :{text.count(chr(10), 0, m.start()) + 1}" for m in SYMBOL.finditer(text)
        )[:40]
    if path.endswith(".md"):
        return tuple(line.strip() for line in text.splitlines() if line.startswith("#"))[:20]
    return ()


_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _sections(path: str, text: str) -> list[DocSection]:
    """Split Markdown at headings outside code fences. Other formats are one section."""
    if not text.strip():
        return []
    if not path.lower().endswith((".md", ".mdx")):
        prose = text.strip()
        return [DocSection(path, 1, path, prose if len(prose) <= SECTION_CHARS else None)]
    out: list[DocSection] = []
    heading, start = path, 1
    body: list[str] = []
    fence = ""

    def flush() -> None:
        prose = "\n".join(body).strip()
        if prose:
            out.append(
                DocSection(path, start, heading, prose if len(prose) <= SECTION_CHARS else None)
            )

    for n, line in enumerate(text.splitlines(), 1):
        if marker := _FENCE.match(line):
            delimiter, rest = marker.groups()
            if not fence:
                fence = delimiter
            elif delimiter.startswith(fence) and not rest.strip():
                fence = ""
        m = None if fence else _HEADING.match(line)
        if m:
            flush()
            heading, start = m.group(2), n
            body = []
        else:
            body.append(line)
    flush()
    return out


def _commands(repo: Repo) -> list[CommandFact]:
    found: dict[str, CommandFact] = {}

    def add(role: str, command: str, source: str) -> None:
        found.setdefault(role, CommandFact(role, command, source))

    for name in ("Makefile", "justfile"):
        text = repo.text(name)
        if not text:
            continue
        runner = "make" if name == "Makefile" else "just"
        for lineno, line in enumerate(text.splitlines(), 1):
            m = re.match(r"^([A-Za-z][\w-]*)\s*:(?!=)", line)
            if not m:
                continue
            target = m.group(1)
            for role, names in _TARGETS.items():
                if target in names:
                    add(role, f"{runner} {target}", f"{name}:{lineno}")

    if pkg := repo.text("package.json"):
        try:
            scripts: dict[str, str] = json.loads(pkg).get("scripts", {})
        except json.JSONDecodeError:
            scripts = {}
        pm = next((pm for lock, pm in _LOCKS.items() if repo.exists(lock)), "npm")
        for script in scripts:
            for role, names in _TARGETS.items():
                if script in names:
                    run = f"{pm} test" if script == "test" else f"{pm} run {script}"
                    add(role, run, "package.json scripts")

    if py := repo.text("pyproject.toml"):
        try:
            data = tomllib.loads(py)
        except tomllib.TOMLDecodeError:
            data = {}
        prefix = "uv run " if repo.exists("uv.lock") else ""
        blob = py.lower()
        if "pytest" in blob:
            add("test", f"{prefix}pytest", "pyproject.toml")
        if "ruff" in blob:
            add("lint", f"{prefix}ruff check .", "pyproject.toml")
            add("format", f"{prefix}ruff format .", "pyproject.toml")
        tool = data.get("tool", {})
        if "pyright" in tool or "pyright" in blob:
            add("typecheck", f"{prefix}pyright", "pyproject.toml")
        elif "mypy" in tool or "mypy" in blob:
            add("typecheck", f"{prefix}mypy .", "pyproject.toml")

    if repo.exists("Cargo.toml"):
        add("test", "cargo test", "Cargo.toml")
        add("lint", "cargo clippy -- -D warnings", "Cargo.toml")
        add("format", "cargo fmt --check", "Cargo.toml")
    if repo.exists("go.mod"):
        add("test", "go test ./...", "go.mod")
        add("lint", "go vet ./...", "go.mod")
    return list(found.values())


_TARGETS = {
    "test": {"test", "tests"},
    "lint": {"lint"},
    "typecheck": {"typecheck", "type-check", "types", "tsc"},
    "format": {"fmt", "format"},
    "build": {"build"},
    "check": {"check", "verify", "ci"},
}
_LOCKS = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lockb": "bun", "bun.lock": "bun"}


def find_files(files: list[str], query: str, limit: int) -> list[str]:
    """Files for a name typed in part: every letter of `query` in order, the closest match first."""
    wanted = query.lower().replace(" ", "")
    ranked: list[tuple[int, int, str]] = []
    for path in files:
        low = path.lower()
        name = low.rsplit("/", 1)[-1]
        if name.startswith(wanted):
            rank = 0
        elif wanted in name:
            rank = 1
        elif wanted in low:
            rank = 2
        elif _in_order(wanted, name):
            rank = 3
        elif _in_order(wanted, low):
            rank = 4
        else:
            continue
        ranked.append((rank, len(path), path))
    return [path for _, _, path in sorted(ranked)[:limit]]


def _in_order(wanted: str, text: str) -> bool:
    rest = iter(text)
    return all(letter in rest for letter in wanted)
