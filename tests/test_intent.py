"""Which mode a request gets. The prompts are written like the ones people type: lower case,
missing question marks, Polish without diacritics."""

import pytest

from jamnik.intent import route
from jamnik.ir import Mode

ASK, INVESTIGATE, PLAN, REVIEW = Mode.ASK, Mode.INVESTIGATE, Mode.PLAN, Mode.REVIEW
IMPLEMENT, VERIFY = Mode.IMPLEMENT, Mode.VERIFY


@pytest.mark.parametrize(
    ("raw", "mode"),
    [
        # The request that started this: no question mark at the end.
        ("is this ui good? if not what can i do to make this ui look better", ASK),
        ("how does the cart total work", ASK),
        ("which files define the api", ASK),
        ("what about adding a cache?", ASK),
        ("can we even support postgres here?", ASK),
        ("should we split this module", ASK),
        ("czy ten endpoint wymaga logowania", ASK),
        ("jak dziala liczenie rabatow", ASK),
        ("gdzie jest konfiguracja bazy?", ASK),
        ("wyjaśnij mi co robi ten moduł", ASK),
        ("I want to understand the billing flow", ASK),
        ("the docs mention a cache, where is it", IMPLEMENT),  # no cue at a sentence start
        ("why does checkout fail for guests", INVESTIGATE),
        ("dlaczego testy trwają tak długo?", INVESTIGATE),
        ("zbadaj skad biora sie duplikaty zamowien", INVESTIGATE),
        ("sprawdź czy gdzieś jeszcze używamy starego klienta", INVESTIGATE),
        ("find the root cause of the memory leak", INVESTIGATE),
        ("why does it add and remove rows twice", INVESTIGATE),
        ("plan the migration to postgres 17", PLAN),
        ("przygotuj plan wdrożenia płatności", PLAN),
        ("write a plan for splitting the monolith", PLAN),
        ("zaproponuj architekturę powiadomień", PLAN),
        ("review the payment module", REVIEW),
        ("oceń ten interfejs", REVIEW),
        ("zrób code review ostatnich zmian", REVIEW),
        ("przejrzyj ostatni PR pod kątem bezpieczeństwa", REVIEW),
        ("run the tests", VERIFY),
        ("odpal testy i linter", VERIFY),
        ("sprawdź czy testy przechodzą", VERIFY),
        ("zweryfikuj moje zmiany", VERIFY),
        ("dodaj endpoint do eksportu zamówień", IMPLEMENT),
        ("make the thing nicer", IMPLEMENT),
        ("add a code review step to CI", IMPLEMENT),
        ("add a pricing plan page", IMPLEMENT),
        ("can you add dark mode?", IMPLEMENT),
        ("czy możesz naprawić logowanie?", IMPLEMENT),
        ("mozesz dodac paginacje do listy", IMPLEMENT),
        ("login crashes when email has uppercase letters", IMPLEMENT),
        ("jak klikam zapisz to wywala blad", IMPLEMENT),
        ("strona produktu ładuje się za wolno", IMPLEMENT),
        ("review the parser and fix what you find", IMPLEMENT),
        ("przejrzyj koszyk i popraw błędy", IMPLEMENT),
        ("why is the total wrong? fix it", IMPLEMENT),
        ("dlaczego to nie działa, napraw to", IMPLEMENT),
        ("run the tests and fix the failures", IMPLEMENT),
        ("zaprojektuj i zaimplementuj tryby pracy", IMPLEMENT),
    ],
)
def test_the_mode_follows_what_the_sentence_asks_for(raw: str, mode: Mode) -> None:
    assert route(raw).mode is mode


@pytest.mark.parametrize(
    ("raw", "mode"),
    [
        ("review the parser, don't change anything", REVIEW),
        ("fix ideas for the header? do not edit any files", ASK),
        ("napisz co poprawić w koszyku, nie zmieniaj niczego", ASK),
        ("popraw nagłówek, nie zmieniaj niczego innego", IMPLEMENT),
        ("popraw rabat bez zmian w API", IMPLEMENT),
        ("fix the total, don't change anything else", IMPLEMENT),
        ("add a read-only mode to the editor", IMPLEMENT),
    ],
)
def test_a_request_to_change_nothing_is_never_a_change(raw: str, mode: Mode) -> None:
    assert route(raw).mode is mode


def test_autopilot_is_never_chosen_for_the_user() -> None:
    assert route("autopilot: do everything end to end").mode is not Mode.AUTOPILOT


def test_the_reason_says_when_the_mode_is_only_a_default() -> None:
    assert "Nothing marks it as a question" in route("koszyk na mobile").reason
