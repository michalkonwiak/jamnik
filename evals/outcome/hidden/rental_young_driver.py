from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal

from rental.models import Car, Customer, Reservation
from rental.pricing import base_price, quote

START = date(2026, 5, 4)


def surcharge(base: int) -> int:
    return int((Decimal(base) * 15 / 100).quantize(Decimal(1), ROUND_HALF_EVEN))


def test_driver_under_25_pays_fifteen_percent_rounded_half_to_even() -> None:
    car = Car("WA1", "compact", 1070)
    r = Reservation(1, "WA1", 1, START, START)
    young = Customer(1, "a@b.pl", date(2002, 1, 1))
    base = base_price(r, car)
    assert quote(r, car, young) == base + surcharge(base)


def test_driver_turning_25_on_the_start_date_pays_no_surcharge() -> None:
    car = Car("WA1", "compact", 10000)
    r = Reservation(1, "WA1", 1, START, START)
    birthday = Customer(1, "a@b.pl", date(2001, 5, 4))
    assert quote(r, car, birthday) == base_price(r, car)


def test_driver_one_day_short_of_25_pays_the_surcharge() -> None:
    car = Car("WA1", "compact", 10000)
    r = Reservation(1, "WA1", 1, START, START)
    almost = Customer(1, "a@b.pl", date(2001, 5, 5))
    base = base_price(r, car)
    assert quote(r, car, almost) == base + surcharge(base)
