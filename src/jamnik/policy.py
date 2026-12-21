"""Deterministic engineering policy: task kind, risk, workflow, and Definition of Done.

Kept as tables so a change in policy is one edit in one place, and so the same request
always gets the same process regardless of which model compiled it.
"""

from __future__ import annotations

import re

from jamnik.ir import Kind, Risk, StayIn
from jamnik.repo import Repo

_KIND_PATTERNS: dict[Kind, tuple[str, ...]] = {
    Kind.BUGFIX: (
        r"\bfix",
        r"\bbug",
        r"\bbroken",
        r"\bcrash",
        r"\berror",
        r"\bfail",
        r"\bregress",
        r"\bnapraw",
        r"\bbł[ąę]d",
        r"\bnie dzia[łl]a",
        r"\bpsuje",
        r"\bwywala",
        r"\bwyj[ąa]tek",
        r"\b[źz]le\b",
        r"\bnie powinn",
    ),
    Kind.REFACTOR: (
        r"\brefactor",
        r"\brename",
        r"\bextract",
        r"\bclean ?up",
        r"\bdedup",
        r"\bmove ",
        r"\brefaktor",
        r"\bprzenie[śs]",
        r"\bwydziel",
        r"\bzmie[ńn] nazw",
        r"\bupro[śs]",
    ),
    Kind.PERFORMANCE: (
        r"\bperf",
        r"\bslow",
        r"\bfaster",
        r"\blatency",
        r"\bspeed",
        r"\boptimi[sz]",
        r"\bwolno",
        r"\bwolny",
        r"\bszybciej",
        r"\bwydajno",
        r"\bprzyspiesz",
    ),
    Kind.MIGRATION: (
        r"\bmigrat",
        r"\bschema change",
        r"\bbackfill",
        r"\bupgrade\b",
        r"\bmigracj",
        r"\bprzejd[źz] na",
        r"\bzaktualizuj (?:wersj|framework)",
    ),
    Kind.TEST: (r"\badd tests?\b", r"\bcoverage", r"\btest(?:y|ów)?\b", r"\bpokryci"),
    Kind.DOCS: (r"\bdocs?\b", r"\breadme", r"\bdocument", r"\bdokumentacj", r"\bopisz"),
    Kind.REVIEW: (r"\breview", r"\baudit", r"\bprzejrzyj", r"\bzrecenzuj", r"\baudyt"),
    Kind.INVESTIGATE: (
        r"\bwhy\b",
        r"\bhow does",
        r"\bexplain",
        r"\binvestigate",
        r"\bwhere is",
        r"\?\s*$",
        r"\bdlaczego",
        r"\bjak dzia[łl]a",
        r"\bwyja[śs]nij",
        r"\bzbadaj",
        r"\bgdzie jest",
        r"\bczy\b",
    ),
    Kind.FEATURE: (
        r"\badd\b",
        r"\bimplement",
        r"\bcreate",
        r"\bbuild",
        r"\bsupport",
        r"\bendpoint",
        r"\bdodaj",
        r"\bzaimplementuj",
        r"\bstw[óo]rz",
        r"\bzr[óo]b",
        r"\bnapisz",
        r"\bobs[łl]u[żg]",
    ),
    Kind.CHORE: (r"\bbump", r"\bdependenc", r"\bconfig", r"\bci\b", r"\bzale[żz]no[śs]c"),
}

_PRIORITY = (
    Kind.MIGRATION,
    Kind.BUGFIX,
    Kind.PERFORMANCE,
    Kind.REFACTOR,
    Kind.REVIEW,
    Kind.DOCS,
    Kind.TEST,
    Kind.FEATURE,
    Kind.INVESTIGATE,
    Kind.CHORE,
)


def classify(raw: str) -> Kind:
    text = raw.lower()
    hits = {k: sum(bool(re.search(p, text)) for p in ps) for k, ps in _KIND_PATTERNS.items()}
    best = max(hits.values())
    if best == 0:
        return Kind.FEATURE
    return next(k for k in _PRIORITY if hits[k] == best)


_SENSITIVE = re.compile(
    r"auth|login|logow|password|has[łl]|token|session|payment|p[łl]atno|billing|invoice|"
    r"faktur|migrat|schema|security|crypto|permission|uprawnie|secret|terraform|infra|"
    r"deploy|\.github/workflows|dockerfile|k8s|helm",
    re.IGNORECASE,
)
_DESTRUCTIVE = re.compile(
    r"\bdrop\b|\btruncate\b|\bdelete (?:all|data|users)|\bprod(?:uction)?\b|"
    r"usu[ńn] (?:dane|wszystk)|na produkcji|\bprodukcj",
    re.IGNORECASE,
)


def assess_risk(raw: str, kind: Kind, paths: list[str], repo: Repo) -> tuple[Risk, list[str]]:
    reasons: list[tuple[Risk, str]] = []
    if kind is Kind.MIGRATION:
        reasons.append((Risk.HIGH, "migrations change persistent state"))
    if m := _DESTRUCTIVE.search(raw):
        reasons.append((Risk.HIGH, f"request mentions '{m.group(0)}'"))
    touched = sorted({m.group(0).lower() for p in [raw, *paths] for m in _SENSITIVE.finditer(p)})
    if touched:
        reasons.append((Risk.MEDIUM, f"sensitive area: {', '.join(touched[:4])}"))
    if len(paths) > 5:
        reasons.append((Risk.MEDIUM, f"{len(paths)} files in scope"))
    if kind not in (Kind.INVESTIGATE, Kind.REVIEW, Kind.DOCS) and not repo.command("test"):
        reasons.append((Risk.MEDIUM, "no test command found, so verification is weaker"))
    if not reasons:
        return Risk.LOW, []
    order = [Risk.LOW, Risk.MEDIUM, Risk.HIGH]
    return max((r for r, _ in reasons), key=order.index), [why for _, why in reasons]


_WORKFLOW: dict[Kind, tuple[str, ...]] = {
    Kind.BUGFIX: (
        "Reproduce the defect and record the failing output.",
        "Write a test that fails for the reported reason.",
        "Fix the root cause at the first point where state goes wrong, not at the symptom.",
        "Run the new test, then the full suite.",
    ),
    Kind.FEATURE: (
        "Read the files under Context and follow their existing patterns.",
        "Implement the smallest change that meets every acceptance criterion.",
        "Add a test per acceptance criterion that asserts observable behavior.",
    ),
    Kind.REFACTOR: (
        "Run the suite first and record the green baseline.",
        "Change structure in small steps and run the tests after each step.",
        "Do not change behavior. Tests change only for renames.",
    ),
    Kind.PERFORMANCE: (
        "Measure a baseline with a benchmark another person can rerun.",
        "Find the limiting factor before you change code.",
        "Re-measure with the same benchmark and report both numbers.",
    ),
    Kind.MIGRATION: (
        "Write the forward step and its rollback.",
        "Run both against a copy of realistic data.",
        "Compare row counts and invariants before and after.",
    ),
    Kind.TEST: (
        "Test observable behavior, not internals.",
        "Break the behavior on purpose once and confirm each new test fails.",
    ),
    Kind.DOCS: (
        "Check every statement against the code.",
        "Run each command and example you document.",
    ),
    Kind.REVIEW: (
        "Read the diff and the code it touches.",
        "Report each finding with file:line and a concrete failure scenario.",
        "Do not edit files.",
    ),
    Kind.INVESTIGATE: (
        "Do not edit files.",
        "Back each claim with file:line evidence.",
        "Label each claim as verified, inferred, or unknown.",
    ),
    Kind.CHORE: ("Make the change.", "Run the checks under Definition of Done."),
}

# Review and proof of the checks belong to the orchestrator (`jamnik verify`, the review loop),
# which runs them once and only when needed. Asking the agent for them costs a full context
# resend per extra turn (ADR 0007). Only high risk keeps a review the agent must request.
_RISK_STEPS: dict[Risk, tuple[str, ...]] = {
    Risk.LOW: (),
    Risk.MEDIUM: (),
    Risk.HIGH: (
        "Before editing, write a plan with a rollback path and stop for approval.",
        "Keep every step reversible: a flag, a down migration, or a revert-ready commit.",
        "Get an independent review of the diff before you report done.",
    ),
}

# A headless run has no one to approve a plan mid-run, and JAMNIK reviews high-risk diffs
# itself (ADR 0008). Asking the agent to stop or to get its own review there either stalls the
# run or pays for a second review.
_UNATTENDED_RISK_STEPS: dict[Risk, tuple[str, ...]] = {
    Risk.LOW: (),
    Risk.MEDIUM: (),
    Risk.HIGH: (
        "Start your report with a short plan and its rollback path, then carry it out. No one "
        "approves it mid-run: JAMNIK verifies and reviews the diff when you finish.",
        "Keep every step reversible: a flag, a down migration, or a revert-ready commit.",
    ),
}

_EDIT = r"(?:zmie[nń]\w*|edytuj|modyfikuj|ruszaj|dotykaj|change|edit|touch|modify)"
_ONLY = r"(?:tylko|wy[lł][aą]cznie|only)"
_SCOPE = re.compile(rf"\b(?:{_EDIT}\s+{_ONLY}|{_ONLY}\s+{_EDIT})\s+(.*)", re.IGNORECASE)
_KEEP_OUT = re.compile(
    r"\b(?:nie\s+(?:ruszaj|zmieniaj|edytuj|dotykaj|modyfikuj)|(?:don'?t|do\s+not|never)\s+"
    r"(?:touch|change|edit|modify))\s+(.*)",
    re.IGNORECASE,
)
_TESTS_WORD = re.compile(r"^(?:test(?:s|y|[oó]w)?|test\s+files)$", re.IGNORECASE)
_JOINERS = frozenset(
    {
        "i",
        "oraz",
        "lub",
        "ani",
        "and",
        "or",
        "nor",
        "w",
        "the",
        "any",
        "plik",
        "pliki",
        "file",
        "files",
    }
)


def _paths(clause: str, repo: Repo) -> tuple[list[str], bool]:
    """Existing repository paths listed at the start of `clause`, and whether it names the
    tests. Reading stops at the first word that is neither."""
    root = repo.root.resolve()
    paths: list[str] = []
    tests = False
    for token in re.split(r"[\s,]+", clause):
        word = token.strip("`'\"").rstrip(".;:!?)")
        if word.lower() in _JOINERS or not word:
            continue
        if _TESTS_WORD.match(word):
            tests = True
            continue
        if "/" not in word and "." not in word:
            break
        path = word.rstrip("/")
        target = (root / path).resolve()
        if target.is_relative_to(root) and target.exists():
            paths.append(path)
    return paths, tests


def scope(raw: str, repo: Repo) -> StayIn | None:
    """What the request limits the change to ("zmień tylko src/x.py", "only touch src/x.py") or
    keeps out of it ("nie ruszaj testów", "don't touch src/y.py"). Only paths that exist inside
    the repository count; a request that names none gets no scope."""
    allowed = _paths(m.group(1), repo)[0] if (m := _SCOPE.search(raw)) else []
    forbidden, keep_tests = (
        _paths(k.group(1), repo) if (k := _KEEP_OUT.search(raw)) else ([], False)
    )
    if not (allowed or forbidden or keep_tests):
        return None
    return StayIn(allowed=tuple(allowed), forbidden=tuple(forbidden), keep_tests=keep_tests)


def describe(limit: StayIn) -> str:
    parts: list[str] = []
    if limit.allowed:
        parts.append(f"Change only {', '.join(limit.allowed)}")
    if limit.forbidden:
        parts.append(f"leave {', '.join(limit.forbidden)} unchanged")
    if limit.keep_tests:
        parts.append("leave existing test files unchanged (new tests are fine)")
    text = "; ".join(parts)
    return f"{text[0].upper()}{text[1:]}, as the request says."


_READ_ONLY = (Kind.INVESTIGATE, Kind.REVIEW)
CHECK_ROLES = ("test", "lint", "typecheck", "check")


def is_read_only(kind: Kind) -> bool:
    """Task kinds that must leave the working tree unchanged."""
    return kind in _READ_ONLY


def workflow(kind: Kind, risk: Risk, unattended: bool = False) -> tuple[str, ...]:
    """The steps for the agent. `unattended` is a headless run: nobody answers mid-run."""
    if kind in _READ_ONLY:
        return _WORKFLOW[kind]
    return _WORKFLOW[kind] + (_UNATTENDED_RISK_STEPS if unattended else _RISK_STEPS)[risk]


def definition_of_done(kind: Kind, repo: Repo) -> tuple[str, ...]:
    if kind in _READ_ONLY:
        return (
            "Every question in the request has an answer backed by file:line evidence.",
            "No file in the repository was modified.",
        )
    commands = [c.command for role in CHECK_ROLES if (c := repo.command(role))]
    checks = (f"This passes, run as one command: `{' && '.join(commands)}`.",) if commands else ()
    return (
        "Each acceptance criterion is met.",
        *checks,
        "The diff touches only what the request needs. No unrelated edits.",
        "Report in a few lines what changed and whether the checks passed. "
        "The checks are re-run independently, so do not paste their output.",
    )
