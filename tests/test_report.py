"""The change report: what the person must do first, and what each item rests on."""

from jamnik.behavior import Behavior
from jamnik.report import Advice, ReviewNote, Standing, build
from jamnik.verify import Basis, Bundle, Finding, Verdict


def finding(id: str, verdict: Verdict, decision: bool = False) -> Finding:
    return Finding(id=id, statement=f"{id} holds.", verdict=verdict, reason="r", decision=decision)


def bundle(*checks: Finding, behavior: Behavior | None = None) -> Bundle:
    return Bundle(
        compile_id=1,
        at=0.0,
        head="h",
        diff_sha256="d",
        changed_files=("src/a.py",),
        criteria=(),
        checks=checks,
        runs=(),
        behavior=behavior,
    )


def test_confirmed_checks_and_nothing_else_can_be_taken_within_the_evidence() -> None:
    behavior = Behavior(added=("tests/test_a.py::test_new",))

    report = build(bundle(finding("DoD-test", Verdict.CONFIRMED), behavior=behavior))

    assert report.advice is Advice.TAKE
    assert report.summary == (
        "All checks confirmed (1); within that evidence the change can be taken. "
        "Compare the new behavior (1 test) with your request."
    )


def test_a_model_finding_is_a_possible_problem_and_never_confirms_or_refutes() -> None:
    report = build(
        bundle(finding("DoD-test", Verdict.CONFIRMED)),
        [ReviewNote(file="src/a.py", problem="drops the audit record")],
        "codex gpt-6.2-sol",
    )

    [review] = [i for i in report.items if i.id == "Review-1"]
    assert report.advice is Advice.READ
    assert (review.status, review.basis) == (Standing.RISK, Basis.MODEL)
    assert review.source == "review by codex gpt-6.2-sol"
    assert review.about == ("src/a.py",)


def test_items_come_most_urgent_first_and_a_confirmed_problem_holds_the_change() -> None:
    report = build(
        bundle(
            finding("DoD-lint", Verdict.CONFIRMED),
            finding("Rules-approve", Verdict.INCONCLUSIVE, decision=True),
            finding("DoD-typecheck", Verdict.INCONCLUSIVE),
            finding("DoD-test", Verdict.REFUTED),
        )
    )

    assert [(i.id, i.status) for i in report.items] == [
        ("DoD-test", Standing.PROBLEM),
        ("Rules-approve", Standing.DECIDE),
        ("DoD-typecheck", Standing.UNVERIFIED),
        ("DoD-lint", Standing.CONFIRMED),
    ]
    assert report.advice is Advice.HOLD


def test_behavior_that_could_not_be_determined_or_tested_needs_reading() -> None:
    behavior = Behavior(added=None, untested=("src/a.py",), notes=("no test changed",))

    report = build(bundle(finding("DoD-test", Verdict.CONFIRMED), behavior=behavior))

    assert report.advice is Advice.READ
    assert {i.id: i.status for i in report.items} == {
        "DoD-test": Standing.CONFIRMED,
        "Behavior-untested": Standing.RISK,
        "Behavior-added": Standing.UNVERIFIED,
    }
    assert report.summary == (
        "Read before taking: 1 possible problem, 1 item not verified. 1 confirmed."
    )


def test_nothing_checked_is_never_advice_to_take() -> None:
    report = build(bundle())

    assert report.advice is Advice.READ
    assert report.summary == "Nothing was checked: read the diff before taking."
