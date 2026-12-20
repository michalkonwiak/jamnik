# Shop domain rules

## Prices and tax

- Item prices are net, in integer cents.
- VAT is 23%. It applies to items and to shipping.
- Compute VAT once, on the net order total (items plus shipping), and round half up to a whole cent.

## Discounts

- A discount is a whole-number percentage of the cart subtotal.
- The discount amount is rounded half up to a whole cent.

## Shipping

- Standard shipping costs whatever the carrier quote says (`shipping_cents`).
- Orders whose cart subtotal is 20000 cents (200 PLN) or more ship free.

## Cart

- Every item in a cart has a quantity of at least 1.

## Accounts

- Emails are case-insensitive. Accounts are stored under the lowercase email.
