from datetime import date

from booking.models import Booking, Room
from booking.service import BookingService


def price(rate: int, checkin: date, checkout: date) -> int:
    s = BookingService([Room("A", capacity=2, rate_cents=rate)])
    return s.total_price_cents(Booking("A", "ann", checkin, checkout))


def test_each_night_is_priced_by_its_own_date() -> None:
    assert price(10000, date(2026, 6, 30), date(2026, 7, 2)) == 25000
    assert price(10000, date(2026, 8, 31), date(2026, 9, 2)) == 25000


def test_low_season_is_unchanged() -> None:
    assert price(10000, date(2026, 3, 1), date(2026, 3, 4)) == 30000


def test_high_season_night_rounds_half_up() -> None:
    assert price(333, date(2026, 7, 10), date(2026, 7, 11)) == 500
