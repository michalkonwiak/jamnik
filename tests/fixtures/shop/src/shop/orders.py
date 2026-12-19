from shop.cart import Cart


def order_total_cents(cart: Cart, shipping_cents: int) -> int:
    return cart.subtotal_cents() + shipping_cents
