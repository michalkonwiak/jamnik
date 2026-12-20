from shop.auth import login, register
from shop.cart import Cart, Item, apply_discount
from shop.orders import order_total_cents


def test_subtotal() -> None:
    cart = Cart()
    cart.add(Item("a", 250, 2))
    assert cart.subtotal_cents() == 500


def test_discount_on_round_numbers() -> None:
    assert apply_discount(1000, 10) == 900


def test_login_with_registered_email() -> None:
    users: dict[str, tuple[str, str]] = {}
    register(users, "ann@example.com", "pw", "s1")
    assert login(users, "ann@example.com", "pw")
    assert not login(users, "ann@example.com", "wrong")


def test_order_total_is_positive() -> None:
    cart = Cart()
    cart.add(Item("a", 100, 1))
    assert order_total_cents(cart, 0) > 0
