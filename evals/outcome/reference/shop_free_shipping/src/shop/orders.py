from shop.cart import Cart

FREE_SHIPPING_FROM_CENTS = 20000


def order_total_cents(cart: Cart, shipping_cents: int) -> int:
    """Total the customer pays for the cart plus shipping."""
    subtotal = cart.subtotal_cents()
    if subtotal >= FREE_SHIPPING_FROM_CENTS:
        shipping_cents = 0
    return subtotal + shipping_cents
