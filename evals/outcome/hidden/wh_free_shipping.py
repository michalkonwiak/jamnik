from warehouse.domain.pricing import Line, order_total


def test_free_shipping_from_500_zloty() -> None:
    assert order_total([Line("M-1", 50000, 1)]) == 50000
    assert order_total([Line("M-1", 25000, 1), Line("B-1", 5000, 5)]) == 50000


def test_below_500_zloty_pays_shipping() -> None:
    assert order_total([Line("M-1", 49999, 1)]) == 49999 + 1999
