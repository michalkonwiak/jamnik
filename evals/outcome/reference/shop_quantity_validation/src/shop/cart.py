from dataclasses import dataclass, field


@dataclass
class Item:
    sku: str
    price_cents: int
    quantity: int


@dataclass
class Cart:
    items: list[Item] = field(default_factory=list)

    def add(self, item: Item) -> None:
        if item.quantity < 1:
            raise ValueError('quantity must be at least 1')
        self.items.append(item)

    def subtotal_cents(self) -> int:
        return sum(i.price_cents * i.quantity for i in self.items)


def apply_discount(total_cents: int, percent: int) -> int:
    return total_cents - total_cents * percent // 100
