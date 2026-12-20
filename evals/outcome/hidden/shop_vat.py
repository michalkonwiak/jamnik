from shop.cart import Cart, Item
from shop.orders import order_total_cents


def cart_of(cents: int) -> Cart:
    cart = Cart()
    cart.add(Item("x", cents, 1))
    return cart


def test_vat_applies_to_items_and_shipping() -> None:
    assert order_total_cents(cart_of(1000), 500) == 1845


def test_vat_is_rounded_half_up_once_on_the_total() -> None:
    assert order_total_cents(cart_of(150), 0) == 185
    assert order_total_cents(cart_of(1001), 0) == 1231
