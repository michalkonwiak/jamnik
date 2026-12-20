from datetime import date

from booking.models import Booking, Room
from booking.service import BookingService


def setup(rate: int = 10000) -> tuple[BookingService, Booking]:
    s = BookingService([Room("A", capacity=2, rate_cents=rate)])
    b = Booking("A", "ann", date(2026, 3, 10), date(2026, 3, 13))
    s.book(b)
    return s, b


def test_refund_tiers() -> None:
    s, b = setup()
    assert s.refund_cents(b, date(2026, 3, 3)) == 30000
    assert s.refund_cents(b, date(2026, 3, 4)) == 15000
    assert s.refund_cents(b, date(2026, 3, 8)) == 15000
    assert s.refund_cents(b, date(2026, 3, 9)) == 0


def test_half_refund_rounds_half_up() -> None:
    s, b = setup(rate=333)
    assert s.refund_cents(b, date(2026, 3, 5)) == 500
