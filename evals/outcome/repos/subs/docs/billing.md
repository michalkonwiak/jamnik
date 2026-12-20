# Billing rules

## Periods

A subscription is billed per period. `periodStart` is the first day of the period, `periodEnd`
is the first day of the next one. Dates are ISO `YYYY-MM-DD` strings in UTC.

## Plan changes

- Upgrade (new plan costs more): the customer pays the price difference for the days left in the
  period, `(new - old) * daysLeft / daysInPeriod`, rounded half up to a whole cent.
  `daysLeft` counts from the change date (inclusive) to `periodEnd` (exclusive).
- Downgrade: nothing is charged or refunded now. The new price applies from the next period.

## Coupons

- One coupon per subscription.
- A percent coupon takes that percent off, with the discount rounded half up to a whole cent.
- An amount coupon takes a fixed number of cents off.
- A price never goes below zero.

## Money format

- PLN: `1 234,56 zł`
- EUR: `1 234,56 €`
- USD: `$1,234.56`
