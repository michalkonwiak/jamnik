from warehouse.domain.stock import Item
from warehouse.reports.valuation import render, stock_value
from warehouse.storage.store import InventoryStore


def store() -> InventoryStore:
    s = InventoryStore()
    s.add_item(Item("M-1", "Motor", unit_cost=123456, unit_price=150000), on_hand=1)
    s.add_item(Item("B-1", "Bolt", unit_cost=5, unit_price=9), on_hand=2)
    return s


def test_report_shows_zloty() -> None:
    assert "Total: 1 234,66 zł" in render(store())


def test_small_and_large_amounts() -> None:
    s = InventoryStore()
    s.add_item(Item("B-1", "Bolt", unit_cost=7, unit_price=9), on_hand=1)
    assert "Total: 0,07 zł" in render(s)
    s.add_item(Item("M-1", "Motor", unit_cost=100000000, unit_price=1), on_hand=1)
    assert "Total: 1 000 000,07 zł" in render(s)


def test_stock_value_stays_in_grosze() -> None:
    value = stock_value(store())
    assert value == 123466 and isinstance(value, int)
