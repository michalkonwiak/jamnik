from warehouse.domain.pricing import line_total
from warehouse.money import format_pln
from warehouse.storage.store import InventoryStore


def stock_value(store: InventoryStore) -> int:
    """Value of everything on hand at unit cost, in grosze."""
    return sum(
        line_total(store.item(sku).unit_cost, level.on_hand) for sku, level in store.levels.items()
    )


def render(store: InventoryStore) -> str:
    return f"Stock valuation\nItems: {len(store.items)}\nTotal: {format_pln(stock_value(store))}"
