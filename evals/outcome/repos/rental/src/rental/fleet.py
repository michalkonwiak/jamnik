from datetime import date

from rental.models import Car, Reservation


def overlaps(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    return a_start < b_end and b_start < a_end


def available(cars: list[Car], reservations: list[Reservation], start: date, end: date) -> list[Car]:
    taken = {
        r.plate
        for r in reservations
        if r.status == "active" and overlaps(r.start, r.end, start, end)
    }
    return [c for c in cars if c.plate not in taken]
