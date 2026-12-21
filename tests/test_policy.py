from pathlib import Path

import pytest

from jamnik.ir import Kind, Risk
from jamnik.policy import classify, scope, workflow
from jamnik.repo import scan


@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        ("napraw błąd w logowaniu", Kind.BUGFIX),
        ("login crashes when email has uppercase letters", Kind.BUGFIX),
        ("dodaj endpoint do eksportu zamówień", Kind.FEATURE),
        ("refaktoryzuj moduł koszyka, wydziel rabaty", Kind.REFACTOR),
        ("strona produktu ładuje się za wolno", Kind.PERFORMANCE),
        ("migracja tabeli orders na nowy schemat", Kind.MIGRATION),
        ("jak działa liczenie rabatów?", Kind.INVESTIGATE),
        ("przejrzyj ostatni PR pod kątem bezpieczeństwa", Kind.REVIEW),
        ("zaktualizuj README o instalację", Kind.DOCS),
        ("make the thing nicer", Kind.FEATURE),
        ("rabaty sie zle licza przy 33%", Kind.BUGFIX),
        ("item z quantity 0 przechodzi do koszyka, nie powinno", Kind.BUGFIX),
    ],
)
def test_classify_understands_polish_and_english(raw: str, kind: Kind) -> None:
    assert classify(raw) is kind


def test_read_only_work_never_gets_edit_steps() -> None:
    steps = workflow(Kind.INVESTIGATE, Risk.HIGH)
    assert steps[0] == "Do not edit files."
    assert not any("rollback" in s for s in steps)


def test_high_risk_adds_a_stop_for_approval() -> None:
    assert any("stop for approval" in s for s in workflow(Kind.FEATURE, Risk.HIGH))
    assert not any("approval" in s for s in workflow(Kind.FEATURE, Risk.LOW))


def test_agents_are_not_asked_to_prove_or_review_what_the_orchestrator_checks() -> None:
    from jamnik.ir import Kind, Risk
    from jamnik.policy import workflow

    assert not any("review" in step for step in workflow(Kind.FEATURE, Risk.MEDIUM))
    assert any("review" in step for step in workflow(Kind.FEATURE, Risk.HIGH))


@pytest.mark.parametrize(
    ("raw", "paths"),
    [
        ("popraw rabat, zmien tylko src/shop/cart.py", ("src/shop/cart.py",)),
        ("napraw to, edytuj wyłącznie src/shop/cart.py i tests/", ("src/shop/cart.py", "tests")),
        ("fix rounding. Only touch src/shop/cart.py", ("src/shop/cart.py",)),
        (
            "change only src/shop/orders.py, src/shop/cart.py",
            ("src/shop/orders.py", "src/shop/cart.py"),
        ),
        ("zmien tylko src/shop/nope.py", ()),
        ("popraw rabat w src/shop/cart.py", ()),
    ],
)
def test_a_request_that_limits_the_files_gets_a_scope(
    shop: Path, raw: str, paths: tuple[str, ...]
) -> None:
    assert scope(raw, scan(shop)) == paths


def test_unattended_high_risk_work_reports_its_plan_instead_of_stopping() -> None:
    steps = workflow(Kind.FEATURE, Risk.HIGH, unattended=True)
    assert not any("stop for approval" in s for s in steps)
    assert not any("review" in s.lower() and "get" in s.lower() for s in steps)
    assert any("rollback" in s for s in steps)
