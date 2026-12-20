from datetime import date

import pytest

from rental.models import Car, Customer, Reservation
from rental.money import percent_of
from rental.notify import confirmation
from rental.reservations import ReservationError, ReservationService

CAR = Car("WA1", "compact", 10000)


def test_percent_of_rounds_half_to_even() -> None:
    assert percent_of(250, 1) == 2
    assert percent_of(350, 1) == 4


def test_unavailable_car_cannot_be_booked_twice() -> None:
    s = ReservationService([CAR])
    s.create("WA1", 1, date(2026, 5, 4), date(2026, 5, 8))
    with pytest.raises(ReservationError):
        s.create("WA1", 2, date(2026, 5, 6), date(2026, 5, 9))


def test_confirmation_shows_total_in_zloty() -> None:
    r = Reservation(1, "WA1", 1, date(2026, 5, 4), date(2026, 5, 8))
    text = confirmation(Customer(1, "a@b.pl", date(1990, 1, 1)), r, 40050)
    assert "Total: 400,50 zł" in text
