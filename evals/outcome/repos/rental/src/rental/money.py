from decimal import ROUND_HALF_EVEN, Decimal


def percent_of(amount: int, percent: int | Decimal) -> int:
    """`percent`% of `amount` grosze, rounded half to even (ADR 0002)."""
    return int((Decimal(amount) * Decimal(percent) / 100).quantize(Decimal(1), ROUND_HALF_EVEN))
