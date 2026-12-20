from datetime import date

from ledger.db import connect, migrate
from ledger.invoices import create_invoice, get_invoice, late_fee_cents


def invoice(amount: int, paid: int = 0):
    conn = connect()
    migrate(conn)
    invoice_id = create_invoice(conn, "ACME", amount, date(2026, 1, 1))
    if paid:
        conn.execute(
            "UPDATE invoices SET paid_cents = ?, status = 'partial' WHERE id = ?",
            (paid, invoice_id),
        )
    return get_invoice(conn, invoice_id)


def test_fee_accrues_per_full_day_on_the_outstanding_amount() -> None:
    assert late_fee_cents(invoice(100000), date(2026, 1, 25)) == 500
    assert late_fee_cents(invoice(100000, paid=100000 - 60000), date(2026, 1, 25)) == 300


def test_no_fee_on_or_before_the_due_date() -> None:
    assert late_fee_cents(invoice(100000), date(2026, 1, 15)) == 0


def test_fee_rounds_half_up_and_is_capped() -> None:
    assert late_fee_cents(invoice(1000), date(2026, 1, 18)) == 2
    assert late_fee_cents(invoice(100000), date(2029, 1, 1)) == 10000
