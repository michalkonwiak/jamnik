import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

TERMS_DAYS = 14


@dataclass(frozen=True)
class Invoice:
    id: int
    customer: str
    amount_cents: int
    issued_on: date
    due_on: date
    paid_cents: int
    status: str


def create_invoice(conn: sqlite3.Connection, customer: str, amount_cents: int, issued_on: date) -> int:
    due_on = issued_on + timedelta(days=TERMS_DAYS)
    cur = conn.execute(
        "INSERT INTO invoices (customer, amount_cents, issued_on, due_on) VALUES (?, ?, ?, ?)",
        (customer, amount_cents, issued_on.isoformat(), due_on.isoformat()),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def get_invoice(conn: sqlite3.Connection, invoice_id: int) -> Invoice:
    row = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    return Invoice(
        id=row["id"],
        customer=row["customer"],
        amount_cents=row["amount_cents"],
        issued_on=date.fromisoformat(row["issued_on"]),
        due_on=date.fromisoformat(row["due_on"]),
        paid_cents=row["paid_cents"],
        status=row["status"],
    )


def record_payment(conn: sqlite3.Connection, invoice_id: int, amount_cents: int, paid_on: date) -> None:
    invoice = get_invoice(conn, invoice_id)
    conn.execute(
        "INSERT INTO payments (invoice_id, amount_cents, paid_on) VALUES (?, ?, ?)",
        (invoice_id, amount_cents, paid_on.isoformat()),
    )
    if amount_cents == invoice.amount_cents:
        conn.execute(
            "UPDATE invoices SET paid_cents = ?, status = 'paid' WHERE id = ?",
            (amount_cents, invoice_id),
        )
    conn.commit()


def is_overdue(invoice: Invoice, today: date) -> bool:
    return invoice.status != "paid" and today >= invoice.due_on


def late_fee_cents(invoice: Invoice, today: date) -> int:
    days = (today - invoice.due_on).days
    if days <= 0:
        return 0
    outstanding = invoice.amount_cents - invoice.paid_cents
    fee = (outstanding * days * 5 + 5000) // 10000
    return min(fee, (invoice.amount_cents * 10 + 50) // 100)
