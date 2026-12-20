from shop.cart import Cart


def order_total_cents(cart: Cart, shipping_cents: int) -> int:
    """Total the customer pays for the cart plus shipping."""
    net = cart.subtotal_cents() + shipping_cents
    return net + (net * 23 + 50) // 100
