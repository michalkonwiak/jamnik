# Ledger domain rules

## Invoices

- Invoice numbers have the form `FV/<year>/<seq>`, where `<year>` is the issue year and `<seq>` is a 4-digit sequence, zero-padded, starting at 0001 and restarting every year. Example: `FV/2026/0007`.
- Payment terms are 14 days. The due date is the issue date plus 14 days.
- An invoice is overdue from the day after its due date. On the due date itself it is not overdue.
- Every invoice has a currency, an ISO 4217 code. The default is `PLN`.

## Payments

- A payment reduces the outstanding amount. Status is `unpaid` with nothing paid, `partial` while something is still outstanding, and `paid` when nothing is.
- A payment larger than the outstanding amount is rejected with `ValueError`, and nothing is recorded.

## Late fees

- Late fee: 0.05% of the outstanding amount for each full day overdue.
- Round the fee half up to a whole cent.
- The fee never exceeds 10% of the invoice amount.
