from shop.cart import Cart, Item, apply_discount


def test_subtotal() -> None:
    cart = Cart()
    cart.add(Item("a", 250, 2))
    assert cart.subtotal_cents() == 500


def test_discount() -> None:
    assert apply_discount(1000, 10) == 900
