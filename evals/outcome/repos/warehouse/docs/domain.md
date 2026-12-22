# Warehouse domain

## Items and stock

- **Item**: a product with a SKU, a name, a unit cost (what we paid), a unit price (what we charge), and a minimum stock level.
- **On hand**: units physically in the warehouse.
- **Reserved**: units promised to open reservations.
- **Available**: on hand minus reserved. Available can never go below zero; an adjustment or reservation that would make it negative is rejected with `ValueError`.
- **Low stock**: available falls below the item's minimum stock. The warehouse team gets one alert when an item crosses below its minimum, not on every later change while it stays low.

## Reservations

A reservation holds a quantity of one item for a customer. It is `open` when created and `cancelled` when the customer cancels it. Cancelling releases the reserved units. Records are never deleted (ADR 0003). Cancelling a reservation that is already cancelled is an error (`ValueError`).

## Orders

- **Line total**: unit price times quantity, minus the volume discount, rounded to a whole grosz per line (ADR 0002).
- **Volume discount**: 5% off a line of 10 or more units. Volume discounts apply to sales only; stock valuation is always at unit cost with no discount.
- **Order total**: the sum of line totals plus shipping.
- **Shipping**: free when the sum of line totals is 500,00 zł or more; otherwise 19,99 zł.

## Locations

A storage location has the form `<aisle letter>-<two-digit rack>-<shelf digit>`, for example `A-03-2`. Any other form is rejected with `ValueError`. Items stored before locations existed have none.

## Showing money

Amounts shown to people are written as złoty with a comma and two decimals, thousands separated by a space: `1 234,56 zł`.
