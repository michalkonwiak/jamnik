"""Where a request is probably about. `evals/pointer_eval.py` measures how often that is right."""

from pathlib import Path

from jamnik import locate
from jamnik.repo import scan


def test_the_function_that_does_it_is_found_by_its_body_with_its_lines(shop: Path) -> None:
    (shop / "src/shop/billing.py").write_text(
        "class Invoice:\n"
        "    number: int\n\n"
        "    def close(self) -> None:\n"
        "        raise NotImplementedError\n\n"
        "    def add_surcharge(self, cents: int) -> int:\n"
        '        """Late payments cost extra."""\n'
        "        return cents + 100\n"
    )

    first = locate.find(scan(shop), "late payments should cost more")[0]

    assert first.path == "src/shop/billing.py"
    assert first.symbols[0] == "Invoice.add_surcharge :7-9"


def test_other_languages_are_cut_at_their_symbols(shop: Path) -> None:
    (shop / "web.ts").write_text(
        "export const VAT = 0.23;\n\nexport function invoiceTotal(net: number) {\n"
        "  return net * (1 + VAT);\n}\n\nexport function banner() {\n  return 'hi';\n}\n"
    )
    place = next(p for p in locate.find(scan(shop), "invoiceTotal is wrong") if p.path == "web.ts")
    assert place.symbols == ("invoiceTotal :3-6",)


def test_tests_are_offered_only_when_the_request_is_about_them(shop: Path) -> None:
    repo = scan(shop)
    about = [p.path for p in locate.find(repo, "the discount rounding is wrong")]
    assert not any(p.startswith("tests/") for p in about)
    assert "tests/test_cart.py" in [p.path for p in locate.find(repo, "add tests for discount")]


def test_a_request_that_names_nothing_here_gets_no_places(shop: Path) -> None:
    assert locate.find(scan(shop), "zzz qqq") == []
    assert locate.find(scan(shop), "?") == []
