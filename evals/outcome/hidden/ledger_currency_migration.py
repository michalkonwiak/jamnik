from datetime import date

from ledger.db import MIGRATIONS, connect, migrate
from ledger.invoices import create_invoice, get_invoice


def columns(conn) -> dict[str, object]:
    return {r["name"]: r["dflt_value"] for r in conn.execute("PRAGMA table_info(invoices)")}


def test_fresh_database_has_currency_defaulting_to_pln() -> None:
    conn = connect()
    migrate(conn)
    assert "currency" in columns(conn)
    invoice = get_invoice(conn, create_invoice(conn, "ACME", 1000, date(2026, 3, 1)))
    assert invoice.currency == "PLN"


def test_existing_rows_get_pln_and_migrate_is_repeatable() -> None:
    conn = connect()
    conn.executescript((MIGRATIONS / "001_init.sql").read_text())
    conn.execute("PRAGMA user_version = 1")
    conn.execute(
        "INSERT INTO invoices (customer, amount_cents, issued_on, due_on)"
        " VALUES ('Old', 500, '2025-01-01', '2025-01-15')"
    )
    migrate(conn)
    migrate(conn)
    assert conn.execute("SELECT currency FROM invoices").fetchone()[0] == "PLN"
