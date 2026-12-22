import re
from dataclasses import dataclass

LOCATION = re.compile(r"[A-Z]-\d{2}-\d")


@dataclass
class Item:
    sku: str
    name: str
    unit_cost: int
    unit_price: int
    min_stock: int = 0
    location: str | None = None

    def __post_init__(self) -> None:
        if self.location is not None and not LOCATION.fullmatch(self.location):
            raise ValueError(f"bad location: {self.location!r}")


@dataclass
class StockLevel:
    sku: str
    on_hand: int = 0
    reserved: int = 0

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved


@dataclass
class Reservation:
    id: int
    sku: str
    quantity: int
    customer: str
    status: str = "open"


def adjust(level: StockLevel, delta: int) -> StockLevel:
    """Stock after receiving (delta > 0) or removing (delta < 0) units."""
    new = StockLevel(level.sku, level.on_hand + delta, level.reserved)
    if new.available < 0:
        raise ValueError(f"{level.sku}: only {level.available} available")
    return new


def reserve(level: StockLevel, quantity: int) -> StockLevel:
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    if quantity > level.available:
        raise ValueError(f"{level.sku}: only {level.available} available")
    return StockLevel(level.sku, level.on_hand, level.reserved + quantity)
