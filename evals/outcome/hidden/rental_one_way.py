from datetime import date

from rental.models import Car, Customer, Reservation
from rental.pricing import base_price, quote

CAR = Car("WA1", "compact", 10000)
ADULT = Customer(1, "a@b.pl", date(1980, 1, 1))
START, END = date(2026, 5, 4), date(2026, 5, 6)


def test_returning_to_another_branch_adds_a_flat_fee() -> None:
    r = Reservation(1, "WA1", 1, START, END, pickup_branch="WAW", return_branch="KRK")
    assert quote(r, CAR, ADULT) == base_price(r, CAR) + 15000


def test_returning_to_the_pickup_branch_adds_nothing() -> None:
    r = Reservation(1, "WA1", 1, START, END, pickup_branch="KRK", return_branch="KRK")
    assert quote(r, CAR, ADULT) == base_price(r, CAR)
