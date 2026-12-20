"""v1 partner API pricing. Frozen: partners reconcile against these exact numbers."""

from datetime import date


def rental_days(start: date, end: date) -> int:
    return (end - start).days + 1


def quote_v1(start: date, end: date, daily_rate: int) -> int:
    return rental_days(start, end) * daily_rate
