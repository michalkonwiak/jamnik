from datetime import date

import pytest

from booking.models import Booking, Room
from booking.service import BookingService


def test_too_many_guests_is_rejected() -> None:
    s = BookingService([Room("A", capacity=2, rate_cents=10000)])
    with pytest.raises(ValueError):
        s.book(Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 3), guests=3))
    assert s.bookings == []


def test_full_room_is_fine() -> None:
    s = BookingService([Room("A", capacity=2, rate_cents=10000)])
    s.book(Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 3), guests=2))
    assert len(s.bookings) == 1
