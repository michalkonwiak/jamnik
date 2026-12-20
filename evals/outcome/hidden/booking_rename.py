from datetime import date

from booking.models import Booking


def test_nights_replaces_nights_count() -> None:
    b = Booking("A", "ann", date(2026, 3, 1), date(2026, 3, 4))
    assert b.nights == 3
    assert not hasattr(b, "nights_count")
