import pytest

from jamnik.ir import Kind, Risk
from jamnik.policy import classify, workflow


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
