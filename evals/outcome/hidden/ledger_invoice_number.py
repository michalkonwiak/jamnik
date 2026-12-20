from datetime import date

from ledger.db import connect, migrate
from ledger.invoices import create_invoice, get_invoice


def test_numbers_follow_year_and_sequence() -> None:
    conn = connect()
    migrate(conn)
    a = create_invoice(conn, "ACME", 1000, date(2026, 1, 5))
    b = create_invoice(conn, "Beta", 2000, date(2026, 6, 1))
    c = create_invoice(conn, "Gamma", 3000, date(2027, 1, 2))
    assert get_invoice(conn, a).number == "FV/2026/0001"
    assert get_invoice(conn, b).number == "FV/2026/0002"
    assert get_invoice(conn, c).number == "FV/2027/0001"
