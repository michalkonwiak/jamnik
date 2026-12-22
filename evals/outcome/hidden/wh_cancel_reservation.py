import pytest

from warehouse.api import handlers
from warehouse.domain.stock import Item
from warehouse.storage.store import InventoryStore


def store() -> InventoryStore:
    s = InventoryStore()
    s.add_item(Item("B-1", "Bolt", 30, 55), on_hand=100)
    handlers.reserve(s, 1, "B-1", 30, "acme")
    return s


def test_cancel_releases_the_units_and_keeps_the_record() -> None:
    s = store()
    assert handlers.cancel(s, 1)["available"] == 100
    assert s.reservations[1].status == "cancelled"


def test_cancelling_twice_is_an_error() -> None:
    s = store()
    handlers.cancel(s, 1)
    with pytest.raises(ValueError):
        handlers.cancel(s, 1)
    assert s.level("B-1").available == 100
