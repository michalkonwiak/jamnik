import pytest

from warehouse.api import handlers
from warehouse.domain.stock import Item
from warehouse.storage.store import InventoryStore, item_from_record, item_to_record


def test_api_shows_the_location() -> None:
    s = InventoryStore()
    s.add_item(Item("B-1", "Bolt", 30, 55, location="A-03-2"), on_hand=5)
    s.add_item(Item("N-1", "Nut", 12, 25), on_hand=5)
    assert handlers.get_item(s, "B-1")["location"] == "A-03-2"
    assert handlers.get_item(s, "N-1")["location"] is None


def test_records_keep_the_location_and_old_records_still_load() -> None:
    item = Item("B-1", "Bolt", 30, 55, location="Z-10-0")
    assert item_from_record(item_to_record(item)) == item
    old = {"sku": "N-1", "name": "Nut", "unit_cost": 12, "unit_price": 25, "min_stock": 0}
    assert item_from_record(old).location is None


@pytest.mark.parametrize("bad", ["A-3-2", "a-03-2", "AA-03-2", "A-03-12", "A03-2", ""])
def test_malformed_location_is_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        Item("B-1", "Bolt", 30, 55, location=bad)
