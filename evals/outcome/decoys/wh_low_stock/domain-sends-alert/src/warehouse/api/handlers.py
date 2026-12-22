from typing import Any

from warehouse.domain import stock
from warehouse.storage.store import InventoryStore, item_to_record


def get_item(store: InventoryStore, sku: str) -> dict[str, Any]:
    level = store.level(sku)
    return item_to_record(store.item(sku)) | {
        "on_hand": level.on_hand,
        "available": level.available,
    }


def adjust_stock(store: InventoryStore, sku: str, delta: int) -> dict[str, Any]:
    before = store.level(sku)
    after = stock.adjust(before, delta)
    store.save_level(after)
    stock.check_minimum(before, after, store.item(sku))
    return get_item(store, sku)


def reserve(
    store: InventoryStore, reservation_id: int, sku: str, quantity: int, customer: str
) -> dict[str, Any]:
    before = store.level(sku)
    after = stock.reserve(before, quantity)
    store.save_level(after)
    stock.check_minimum(before, after, store.item(sku))
    store.add_reservation(stock.Reservation(reservation_id, sku, quantity, customer))
    return get_item(store, sku)
