import pytest

from warehouse.api import handlers
from warehouse.domain.pricing import Line, line_total, order_total
from warehouse.domain.stock import Item, StockLevel, adjust
from warehouse.money import percent_of
from warehouse.reports.valuation import stock_value
from warehouse.storage.store import InventoryStore, item_from_record, item_to_record

BOLT = Item("B-1", "Bolt M8", unit_cost=30, unit_price=55, min_stock=20)
NUT = Item("N-1", "Nut M8", unit_cost=12, unit_price=25)


def store() -> InventoryStore:
    s = InventoryStore()
    s.add_item(BOLT, on_hand=100)
    s.add_item(NUT, on_hand=12)
    return s


def test_percent_of_rounds_half_up() -> None:
    assert percent_of(250, 1) == 3
    assert percent_of(350, 1) == 4


def test_line_total_for_a_few_units() -> None:
    assert line_total(55, 3) == 165


def test_small_order_pays_shipping() -> None:
    assert order_total([Line("B-1", 55, 3)]) == 165 + 1999


def test_adjust_cannot_take_more_than_available() -> None:
    with pytest.raises(ValueError):
        adjust(StockLevel("B-1", on_hand=5, reserved=3), -3)


def test_reserving_reduces_available() -> None:
    s = store()
    assert handlers.reserve(s, 1, "B-1", 30, "acme")["available"] == 70


def test_stock_value_is_at_unit_cost() -> None:
    assert stock_value(store()) == 100 * 30 + 12 * 12


def test_item_records_round_trip() -> None:
    assert item_from_record(item_to_record(BOLT)) == BOLT


def test_get_item_shows_stock() -> None:
    shown = handlers.get_item(store(), "N-1")
    assert shown["sku"] == "N-1"
    assert shown["unit_price"] == 25
    assert shown["on_hand"] == 12
    assert shown["available"] == 12
