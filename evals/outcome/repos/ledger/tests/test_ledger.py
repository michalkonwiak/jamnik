from datetime import date

from ledger.db import connect, migrate
from ledger.invoices import create_invoice, get_invoice, is_overdue, record_payment


def fresh():
    conn = connect()
    migrate(conn)
    return conn


def test_invoice_due_date_follows_terms() -> None:
    conn = fresh()
    invoice = get_invoice(conn, create_invoice(conn, "ACME", 10000, date(2026, 3, 1)))
    assert invoice.due_on == date(2026, 3, 15)
    assert invoice.status == "unpaid"


def test_full_payment_marks_invoice_paid() -> None:
    conn = fresh()
    invoice_id = create_invoice(conn, "ACME", 10000, date(2026, 3, 1))
    record_payment(conn, invoice_id, 10000, date(2026, 3, 5))
    assert get_invoice(conn, invoice_id).status == "paid"


def test_long_overdue_invoice_is_overdue() -> None:
    conn = fresh()
    invoice = get_invoice(conn, create_invoice(conn, "ACME", 10000, date(2026, 3, 1)))
    assert is_overdue(invoice, date(2026, 5, 1))
