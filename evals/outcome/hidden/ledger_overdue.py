from datetime import date

from ledger.db import connect, migrate
from ledger.invoices import create_invoice, get_invoice, is_overdue


def test_overdue_starts_the_day_after_the_due_date() -> None:
    conn = connect()
    migrate(conn)
    invoice = get_invoice(conn, create_invoice(conn, "ACME", 1000, date(2026, 3, 1)))
    assert not is_overdue(invoice, date(2026, 3, 14))
    assert not is_overdue(invoice, date(2026, 3, 15))
    assert is_overdue(invoice, date(2026, 3, 16))
