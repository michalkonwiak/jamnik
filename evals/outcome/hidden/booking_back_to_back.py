from datetime import date

import pytest

from booking.models import Booking, Room
from booking.service import BookingConflict, BookingService


def test_stay_starting_on_checkout_day_is_allowed() -> None:
    s = BookingService([Room("A", capacity=2, rate_cents=10000)])
    s.book(Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 5)))
    s.book(Booking("A", "bob", date(2026, 3, 5), date(2026, 3, 8)))
    s.book(Booking("A", "cid", date(2026, 2, 25), date(2026, 3, 1)))
    assert len(s.bookings) == 3


def test_real_overlap_still_conflicts() -> None:
    s = BookingService([Room("A", capacity=2, rate_cents=10000)])
    s.book(Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 5)))
    with pytest.raises(BookingConflict):
        s.book(Booking("A", "bob", date(2026, 3, 4), date(2026, 3, 6)))
