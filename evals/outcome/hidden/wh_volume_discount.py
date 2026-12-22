from warehouse.domain.pricing import Line, line_total, order_total
from warehouse.domain.stock import Item
from warehouse.reports.valuation import stock_value
from warehouse.storage.store import InventoryStore


def test_ten_units_get_five_percent_off_rounded_half_up() -> None:
    assert line_total(55, 10) == 550 - 28
    assert line_total(55, 9) == 495


def test_order_total_sums_discounted_lines() -> None:
    assert order_total([Line("B-1", 55, 10), Line("N-1", 25, 2)]) == 522 + 50 + 1999


def test_stock_valuation_is_never_discounted() -> None:
    s = InventoryStore()
    s.add_item(Item("B-1", "Bolt", unit_cost=30, unit_price=55), on_hand=100)
    assert stock_value(s) == 3000
