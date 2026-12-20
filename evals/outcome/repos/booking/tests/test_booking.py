from datetime import date

import pytest

from booking.models import Booking, Room
from booking.service import BookingConflict, BookingService


def service() -> BookingService:
    return BookingService([Room("A", capacity=2, rate_cents=10000)])


def test_nights_count() -> None:
    assert Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 4)).nights_count == 3


def test_overlapping_stays_conflict() -> None:
    s = service()
    s.book(Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 5)))
    with pytest.raises(BookingConflict):
        s.book(Booking("A", "bob", date(2026, 3, 3), date(2026, 3, 6)))


def test_price_in_low_season() -> None:
    s = service()
    assert s.total_price_cents(Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 4))) == 30000
