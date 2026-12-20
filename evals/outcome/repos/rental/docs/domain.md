# Rental domain

## Glossary

- **Reservation**: a customer's claim on one car from a start date to an end date (both dates, no times).
- **Rental days**: the number of nights between start and end. Monday to Monday is 7 days. A same-day rental counts as 1 day.
- **Base price**: rental days times the car's daily rate.
- **Branch**: the office where a car is picked up or returned.

## Reservation lifecycle

A reservation is `active` when created and `cancelled` when the customer cancels it.
A car is available for a period when no active reservation for it overlaps that period.
Back-to-back reservations (one ends the day the next starts) do not overlap.
