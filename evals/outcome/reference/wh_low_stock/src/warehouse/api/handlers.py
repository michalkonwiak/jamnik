from typing import Any

from warehouse.api import notify
from warehouse.domain import stock
from warehouse.storage.store import InventoryStore, item_to_record


def get_item(store: InventoryStore, sku: str) -> dict[str, Any]:
    level = store.level(sku)
    return item_to_record(store.item(sku)) | {
        "on_hand": level.on_hand,
        "available": level.available,
    }


def _save(store: InventoryStore, before: stock.StockLevel, after: stock.StockLevel) -> None:
    store.save_level(after)
    item = store.item(after.sku)
    if stock.crossed_below_minimum(before, after, item):
        notify.send_alert(f"{item.sku} {item.name}: {after.available} available, minimum {item.min_stock}")


def adjust_stock(store: InventoryStore, sku: str, delta: int) -> dict[str, Any]:
    before = store.level(sku)
    _save(store, before, stock.adjust(before, delta))
    return get_item(store, sku)


def reserve(
    store: InventoryStore, reservation_id: int, sku: str, quantity: int, customer: str
) -> dict[str, Any]:
    before = store.level(sku)
    _save(store, before, stock.reserve(before, quantity))
    store.add_reservation(stock.Reservation(reservation_id, sku, quantity, customer))
    return get_item(store, sku)
