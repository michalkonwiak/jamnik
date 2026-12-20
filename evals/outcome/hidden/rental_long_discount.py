from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from rental.models import Car, Customer, Reservation
from rental.pricing import base_price, quote, rental_days

CAR = Car("WA1", "compact", 10050)
ADULT = Customer(1, "a@b.pl", date(1980, 1, 1))
START = date(2026, 5, 4)


def expected(r: Reservation) -> int:
    base = base_price(r, CAR)
    if rental_days(r.start, r.end) < 7:
        return base
    return base - int((Decimal(base) * 10 / 100).quantize(Decimal(1), ROUND_HALF_EVEN))


def test_long_rentals_get_ten_percent_off_and_short_ones_do_not() -> None:
    lengths = set()
    for nights in range(3, 12):
        r = Reservation(1, "WA1", 1, START, START + timedelta(days=nights))
        lengths.add(rental_days(r.start, r.end) >= 7)
        assert quote(r, CAR, ADULT) == expected(r), nights
    assert lengths == {True, False}
