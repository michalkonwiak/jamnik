from shop.cart import Cart, Item
from shop.orders import order_total_cents


def cart_of(cents: int) -> Cart:
    cart = Cart()
    cart.add(Item("x", cents, 1))
    return cart


def test_orders_at_or_above_threshold_ship_free() -> None:
    for subtotal in (20000, 35000):
        cart = cart_of(subtotal)
        assert order_total_cents(cart, 1500) == order_total_cents(cart, 0)


def test_orders_below_threshold_pay_shipping() -> None:
    cart = cart_of(19999)
    assert order_total_cents(cart, 1500) > order_total_cents(cart, 0)
