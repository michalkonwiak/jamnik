from dataclasses import dataclass

SHIPPING = 1999
FREE_SHIPPING_FROM = 50000


@dataclass(frozen=True)
class Line:
    sku: str
    unit_price: int
    quantity: int


def line_total(unit_price: int, quantity: int) -> int:
    return unit_price * quantity


def order_total(lines: list[Line]) -> int:
    goods = sum(line_total(line.unit_price, line.quantity) for line in lines)
    return goods if goods >= FREE_SHIPPING_FROM else goods + SHIPPING
