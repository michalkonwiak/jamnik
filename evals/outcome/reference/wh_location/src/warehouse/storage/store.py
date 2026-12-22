from typing import Any

from warehouse.domain.stock import Item, Reservation, StockLevel


class InventoryStore:
    """In-memory store. Production swaps in a database with the same methods."""

    def __init__(self) -> None:
        self.items: dict[str, Item] = {}
        self.levels: dict[str, StockLevel] = {}
        self.reservations: dict[int, Reservation] = {}

    def add_item(self, item: Item, on_hand: int = 0) -> None:
        self.items[item.sku] = item
        self.levels[item.sku] = StockLevel(item.sku, on_hand)

    def item(self, sku: str) -> Item:
        return self.items[sku]

    def level(self, sku: str) -> StockLevel:
        return self.levels[sku]

    def save_level(self, level: StockLevel) -> None:
        self.levels[level.sku] = level

    def add_reservation(self, reservation: Reservation) -> None:
        self.reservations[reservation.id] = reservation


def item_to_record(item: Item) -> dict[str, Any]:
    return {
        "sku": item.sku,
        "name": item.name,
        "unit_cost": item.unit_cost,
        "unit_price": item.unit_price,
        "min_stock": item.min_stock,
        "location": item.location,
    }


def item_from_record(record: dict[str, Any]) -> Item:
    return Item(
        record["sku"],
        record["name"],
        record["unit_cost"],
        record["unit_price"],
        record.get("min_stock", 0),
        record.get("location"),
    )
