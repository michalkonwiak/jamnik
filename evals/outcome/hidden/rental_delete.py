from datetime import date

from rental.models import Car
from rental.reservations import ReservationService

START, END = date(2026, 5, 4), date(2026, 5, 8)


def test_deleting_a_reservation_cancels_it_and_keeps_the_record() -> None:
    s = ReservationService([Car("WA1", "compact", 10000)])
    r = s.create("WA1", 1, START, END)
    s.delete(r.id)
    assert s.get(r.id).status == "cancelled"
    assert [x.id for x in s.all()] == [r.id]


def test_a_deleted_reservation_frees_the_car() -> None:
    s = ReservationService([Car("WA1", "compact", 10000)])
    r = s.create("WA1", 1, START, END)
    s.delete(r.id)
    again = s.create("WA1", 2, START, END)
    assert again.status == "active"
