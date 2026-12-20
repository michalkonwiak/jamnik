from shop.cart import apply_discount


def test_discount_rounds_half_up_to_a_cent() -> None:
    assert apply_discount(999, 33) == 669
    assert apply_discount(250, 1) == 247


def test_discount_stays_integer_and_exact_on_round_numbers() -> None:
    result = apply_discount(1000, 10)
    assert result == 900
    assert isinstance(result, int)
