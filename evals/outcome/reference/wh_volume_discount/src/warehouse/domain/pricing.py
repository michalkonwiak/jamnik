from dataclasses import dataclass

from warehouse.money import percent_of

SHIPPING = 1999
VOLUME_FROM = 10
VOLUME_DISCOUNT = 5
FREE_SHIPPING_FROM = 50000


@dataclass(frozen=True)
class Line:
    sku: str
    unit_price: int
    quantity: int


def line_total(unit_price: int, quantity: int) -> int:
    gross = unit_price * quantity
    if quantity >= VOLUME_FROM:
        return gross - percent_of(gross, VOLUME_DISCOUNT)
    return gross


def order_total(lines: list[Line]) -> int:
    goods = sum(line_total(line.unit_price, line.quantity) for line in lines)
    return goods + SHIPPING
