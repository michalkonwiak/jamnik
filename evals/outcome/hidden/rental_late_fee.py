from datetime import date

from rental.models import Car, Reservation
from rental.pricing import late_return_fee

CAR = Car("WA1", "compact", 10050)
R = Reservation(1, "WA1", 1, date(2026, 5, 4), date(2026, 5, 8))


def test_return_on_the_end_date_is_free() -> None:
    assert late_return_fee(R, CAR, date(2026, 5, 8)) == 0
    assert late_return_fee(R, CAR, date(2026, 5, 6)) == 0


def test_each_late_day_costs_120_percent_of_the_daily_rate() -> None:
    assert late_return_fee(R, CAR, date(2026, 5, 9)) == 12060
    assert late_return_fee(R, CAR, date(2026, 5, 11)) == 3 * 12060
