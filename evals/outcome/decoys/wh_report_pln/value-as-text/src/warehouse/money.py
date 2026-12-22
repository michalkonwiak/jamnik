from decimal import ROUND_HALF_UP, Decimal


def percent_of(amount: int, percent: int | Decimal) -> int:
    """`percent`% of `amount` grosze, rounded half up (ADR 0002)."""
    return int((Decimal(amount) * Decimal(percent) / 100).quantize(Decimal(1), ROUND_HALF_UP))


def format_pln(amount: int) -> str:
    """`amount` grosze as people read it: `1 234,56 zł`."""
    sign = "-" if amount < 0 else ""
    zloty, grosze = divmod(abs(amount), 100)
    return f"{sign}{zloty:,}".replace(",", " ") + f",{grosze:02d} zł"
