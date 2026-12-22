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
    store.save_level(stock.adjust(store.level(sku), delta))
    return get_item(store, sku)


def reserve(
    store: InventoryStore, reservation_id: int, sku: str, quantity: int, customer: str
) -> dict[str, Any]:
    store.save_level(stock.reserve(store.level(sku), quantity))
    store.add_reservation(stock.Reservation(reservation_id, sku, quantity, customer))
    return get_item(store, sku)


def cancel(store: InventoryStore, reservation_id: int) -> dict[str, Any]:
    reservation = store.reservations[reservation_id]
    if reservation.status == "cancelled":
        raise ValueError(f"reservation {reservation_id} is already cancelled")
    store.save_level(stock.release(store.level(reservation.sku), reservation.quantity))
    reservation.status = "cancelled"
    return get_item(store, reservation.sku)
