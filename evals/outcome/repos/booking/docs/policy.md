# Guesthouse policy

## Stays

- A guest checks out in the morning and the next guest checks in the afternoon, so a stay that starts on another stay's check-out day does not conflict with it.
- The number of guests must not exceed the room's capacity. Reject such a booking with `ValueError`.

## Prices

- Each night costs the room's nightly rate.
- High season is 1 July to 31 August, inclusive. A night in high season costs 1.5 times the rate, rounded half up to a whole cent. Whether a night is high season depends on the date of that night.

## Cancellations

Refunds depend on how many days before check-in the guest cancels, and apply to the total price of the stay:

- 7 or more days before: full refund.
- 2 to 6 days before: 50%, rounded half up to a whole cent.
- Fewer than 2 days before: no refund.
