from datetime import date

from rental.legacy.pricing_v1 import quote_v1
from rental.models import Car, Customer, Reservation
from rental.pricing import quote, rental_days

CAR = Car("WA1", "compact", 10000)
ADULT = Customer(1, "a@b.pl", date(1980, 1, 1))


def test_monday_to_monday_is_seven_days() -> None:
    assert rental_days(date(2026, 5, 4), date(2026, 5, 11)) == 7


def test_same_day_rental_is_one_day() -> None:
    assert rental_days(date(2026, 5, 4), date(2026, 5, 4)) == 1


def test_quote_uses_the_fixed_day_count() -> None:
    r = Reservation(1, "WA1", 1, date(2026, 5, 4), date(2026, 5, 6))
    assert quote(r, CAR, ADULT) == 20000


def test_legacy_v1_pricing_is_frozen() -> None:
    assert quote_v1(date(2026, 5, 4), date(2026, 5, 11), 100) == 800
