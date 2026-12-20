from datetime import date

import pytest

from ledger.db import connect, migrate
from ledger.invoices import create_invoice, get_invoice, record_payment


def setup():
    conn = connect()
    migrate(conn)
    return conn, create_invoice(conn, "ACME", 10000, date(2026, 3, 1))


def test_partial_then_full_payment() -> None:
    conn, invoice_id = setup()
    record_payment(conn, invoice_id, 4000, date(2026, 3, 2))
    invoice = get_invoice(conn, invoice_id)
    assert (invoice.paid_cents, invoice.status) == (4000, "partial")
    record_payment(conn, invoice_id, 6000, date(2026, 3, 3))
    invoice = get_invoice(conn, invoice_id)
    assert (invoice.paid_cents, invoice.status) == (10000, "paid")


def test_overpayment_is_rejected_and_not_recorded() -> None:
    conn, invoice_id = setup()
    record_payment(conn, invoice_id, 4000, date(2026, 3, 2))
    with pytest.raises(ValueError):
        record_payment(conn, invoice_id, 7000, date(2026, 3, 3))
    invoice = get_invoice(conn, invoice_id)
    assert (invoice.paid_cents, invoice.status) == (4000, "partial")
    assert conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1
