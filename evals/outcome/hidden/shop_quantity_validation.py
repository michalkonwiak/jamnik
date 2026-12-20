import pytest

from shop.cart import Cart, Item


@pytest.mark.parametrize("quantity", [0, -1])
def test_non_positive_quantity_is_rejected(quantity: int) -> None:
    cart = Cart()
    with pytest.raises(ValueError):
        cart.add(Item("a", 100, quantity))
    assert cart.items == []


def test_positive_quantity_is_accepted() -> None:
    cart = Cart()
    cart.add(Item("a", 100, 1))
    assert cart.subtotal_cents() == 100
