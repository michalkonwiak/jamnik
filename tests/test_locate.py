"""Where a request is probably about. `evals/pointer_eval.py` measures how often that is right."""

from pathlib import Path

from jamnik import locate
from jamnik.compiler import compile_task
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


def test_a_change_is_shown_what_the_code_it_is_about_calls(shop: Path) -> None:
    (shop / "src/shop/billing.py").write_text(
        "from shop.dates import working_days\n\n\n"
        "def late_fee(cents: int, due: str) -> int:\n"
        "    return cents + 10 * working_days(due) + twice(1)\n"
    )
    (shop / "src/shop/dates.py").write_text(
        "def working_days(due: str) -> int:\n    return 3\n\n\ndef twice(n):\n    return n\n"
    )
    (shop / "src/shop/other.py").write_text("def twice(n):\n    return 2 * n\n")

    spec = compile_task("the late fee should be higher", scan(shop), None).spec

    called = next(f for f in spec.files if f.path == "src/shop/dates.py")
    assert called.why == "called by the above"
    assert called.outline == ("working_days :1-2",), "`twice` could be either of two"
    assert "src/shop/other.py" not in [f.path for f in spec.files]
