"""One report of a finished change, for the person deciding whether to take it (ADR 0023).

It orders everything verification found by what the person has to do: problems a check
confirmed, decisions only they can make, possible problems nobody confirmed, and what could not
be checked, before what was confirmed. Each item says what it rests on. A model's finding is
always a possible problem, never a confirmed one, and the advice never turns "nothing found"
into "nothing wrong": it is given within the evidence listed.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum

from jamnik.behavior import Behavior
from jamnik.ir import Mode, Model
from jamnik.loop import RunState
from jamnik.verify import Basis, Bundle, Finding, Verdict, VerifyLevel


class Standing(StrEnum):
    PROBLEM = "problem"  # a check confirmed something is wrong
    DECIDE = "decide"  # waits for the person's decision
    RISK = "risk"  # a possible problem no check confirmed
    UNVERIFIED = "unverified"  # not enough evidence either way
    CONFIRMED = "confirmed"  # a check confirmed it


ORDER = tuple(Standing)


class Subject(StrEnum):
    """What an item is about."""

    CRITERION = "criterion"  # an acceptance criterion of the spec
    CHECK = "check"  # the repository's own checks
    RULE = "rule"  # a project rule (jamnik.toml) or the test-integrity rule
    BEHAVIOR = "behavior"  # the behavior delta
    REVIEW = "review"  # the model review


class ReportItem(Model):
    id: str
    status: Standing
    kind: Subject
    basis: Basis
    title: str
    # What produced it: a command, a rule, the import graph, a reviewer.
    source: str
    reason: str
    # Files or tests it concerns, when it names them.
    about: tuple[str, ...] = ()
    limits: str = ""
    action: str = ""
    # The end of the command's output, for an item that needs the person.
    output: str = ""


OUTPUT_LINES = 12


class Advice(StrEnum):
    TAKE = "take"  # nothing to read first, within the evidence listed
    READ = "read"  # take after reading the items that need you
    HOLD = "hold"  # a check confirmed a problem


class ReviewNote(Model):
    """A model reviewer's finding, as the report receives it."""

    file: str
    problem: str


class Report(Model):
    advice: Advice
    summary: str
    behavior: Behavior | None
    items: tuple[ReportItem, ...]
    level: VerifyLevel = VerifyLevel.STANDARD
    # Checks left out by the level or by the user's choice, so their absence is visible.
    not_run: tuple[str, ...] = ()


def _status(f: Finding) -> Standing:
    if f.verdict is Verdict.CONFIRMED:
        return Standing.CONFIRMED
    if f.verdict is Verdict.REFUTED:
        return Standing.PROBLEM
    return Standing.DECIDE if f.decision else Standing.UNVERIFIED


def _kind(f: Finding) -> Subject:
    if f.id.startswith("DoD-"):
        return Subject.CHECK
    if f.id.startswith(("Rules", "Tests-")):
        return Subject.RULE
    return Subject.CRITERION


def _source(f: Finding) -> str:
    if f.command:
        return f.command
    if f.id.startswith("Rules"):
        return "jamnik.toml"
    if f.id.startswith("Level"):
        return "the verification level"
    if f.id.startswith("Tests-"):
        return "the tests before the change"
    if f.basis is Basis.STATIC:
        return "git"
    return "the person" if f.basis is Basis.OBSERVATION else "verification"


def _from_finding(f: Finding, tails: dict[str, str]) -> ReportItem:
    status = _status(f)
    output = ""
    if status is not Standing.CONFIRMED and f.command in tails:
        output = "\n".join(tails[f.command].strip().splitlines()[-OUTPUT_LINES:])
    return ReportItem(
        id=f.id,
        status=status,
        kind=_kind(f),
        basis=f.basis,
        title=f.statement,
        source=_source(f),
        reason=f.reason,
        limits=f.limits,
        action=f.action,
        output=output,
    )


def _from_behavior(b: Behavior) -> list[ReportItem]:
    items: list[ReportItem] = []
    if b.untested:
        items.append(
            ReportItem(
                id="Behavior-untested",
                status=Standing.RISK,
                kind=Subject.BEHAVIOR,
                basis=Basis.STATIC,
                title="No test exercises some of the changed code.",
                source="the import graph",
                reason=f"no test imports {', '.join(b.untested[:5])}",
                about=b.untested,
                limits="Imports are read statically; a test that reaches the code another way "
                "is not seen.",
                action="Check that code by hand, or ask for a test of it.",
            )
        )
    if b.added is None:
        items.append(
            ReportItem(
                id="Behavior-added",
                status=Standing.UNVERIFIED,
                kind=Subject.BEHAVIOR,
                basis=Basis.EXECUTED,
                title="What the change adds could not be determined.",
                source="the change's tests on the code before it",
                reason="; ".join(b.notes),
                limits="Without it, only the diff shows what changed in behavior.",
                action="Read the diff for new behavior, or ask for tests of it.",
            )
        )
    return items


def _from_review(notes: Sequence[ReviewNote], reviewer: str) -> list[ReportItem]:
    return [
        ReportItem(
            id=f"Review-{i}",
            status=Standing.RISK,
            kind=Subject.REVIEW,
            basis=Basis.MODEL,
            title=n.problem,
            source=f"review by {reviewer}",
            reason=f"about {n.file}; a model's reading of the diff and the cited rules",
            about=(n.file,),
            limits="No check confirmed it; it can be wrong.",
            action="Read the code it points at; ignore it if it is wrong.",
        )
        for i, n in enumerate(notes, 1)
    ]


def _summary(advice: Advice, items: Sequence[ReportItem], behavior: Behavior | None) -> str:
    count = {s: sum(i.status is s for i in items) for s in Standing}
    confirmed = count[Standing.CONFIRMED]
    if advice is Advice.HOLD:
        n = count[Standing.PROBLEM]
        return f"Do not take yet: checks confirmed {n} problem{'s' * (n != 1)}."
    if advice is Advice.READ:
        parts = [
            f"{count[s]} {label if count[s] == 1 else plural}"
            for s, label, plural in (
                (Standing.DECIDE, "decision for you", "decisions for you"),
                (Standing.RISK, "possible problem", "possible problems"),
                (Standing.UNVERIFIED, "item not verified", "items not verified"),
            )
            if count[s]
        ]
        return f"Read before taking: {', '.join(parts)}. {confirmed} confirmed."
    added = len(behavior.added or ()) + len(behavior.added_files) if behavior else 0
    tail = (
        f" Compare the new behavior ({added} test{'s' * (added != 1)}) with your request."
        if added
        else ""
    )
    return (
        f"All checks confirmed ({confirmed}); within that evidence the change can be taken.{tail}"
    )


def _checked(items: Sequence[ReportItem]) -> str:
    """The summary when only the checks ran: there is no change to take or to hold."""
    if not items:
        return "No check ran: this project has none JAMNIK can find."
    passed = sum(i.status is Standing.CONFIRMED for i in items)
    failed = sum(i.status is Standing.PROBLEM for i in items)
    if passed == len(items):
        return f"All checks pass ({passed})."
    rest = len(items) - passed - failed
    return f"{failed} failed, {passed} passed" + (f", {rest} could not run." if rest else ".")


def build(
    bundle: Bundle,
    review: Sequence[ReviewNote] = (),
    reviewer: str = "a model",
    not_run: Sequence[str] = (),
) -> Report:
    # The run a check's verdict came from: the full run, otherwise the first narrowed one (old
    # tests and the behavior runs come later and are not the check's evidence).
    tails: dict[str, str] = {}
    for e in bundle.runs:
        if e.selected:
            tails.setdefault(e.command, e.tail)
    tails |= {e.command: e.tail for e in bundle.runs if not e.selected}
    items = [_from_finding(f, tails) for f in (*bundle.checks, *bundle.criteria)]
    if bundle.behavior:
        items += _from_behavior(bundle.behavior)
    items += _from_review(review, reviewer)
    items.sort(key=lambda i: ORDER.index(i.status))
    statuses = {i.status for i in items}
    if Standing.CONFIRMED not in statuses and not statuses - {Standing.CONFIRMED}:
        return Report(
            advice=Advice.READ,
            summary="Nothing was checked: read the diff before taking.",
            behavior=bundle.behavior,
            items=(),
            level=bundle.level,
            not_run=tuple(not_run),
        )
    if Standing.PROBLEM in statuses:
        advice = Advice.HOLD
    elif statuses - {Standing.CONFIRMED}:
        advice = Advice.READ
    else:
        advice = Advice.TAKE
    return Report(
        advice=advice,
        summary=_summary(advice, items, bundle.behavior),
        behavior=bundle.behavior,
        items=tuple(items),
        level=bundle.level,
        not_run=tuple(not_run),
    )


def of_run(state: RunState) -> Report | None:
    """The report of a run that reached verification."""
    if state.bundle is None:
        return None
    if state.mode is Mode.VERIFY:
        report = build(state.bundle)
        return report.model_copy(update={"summary": _checked(report.items)})
    notes = (
        [ReviewNote(file=f.file, problem=f.problem) for f in state.review.findings]
        if (state.review)
        else []
    )
    not_run: list[str] = []
    if not state.reviewed and state.bundle.changed_files and not state.bundle.refuted:
        not_run.append(
            "the model review: it is turned off for this run"
            if state.bundle.level is VerifyLevel.DEEP
            else "the model review: it runs at the deep level, picked for high-risk tasks"
        )
    return build(state.bundle, notes, f"{state.agent} {state.model or ''}".strip(), not_run)
