from datetime import date

from rental.models import Car, Customer, Reservation
from rental.money import percent_of

# Late returns are charged 50% of the daily rate for every started day.


def rental_days(start: date, end: date) -> int:
    return (end - start).days + 1


def base_price(reservation: Reservation, car: Car) -> int:
    return rental_days(reservation.start, reservation.end) * car.daily_rate


def quote(reservation: Reservation, car: Car, customer: Customer) -> int:
    """Total price in grosze for a reservation."""
    base = base_price(reservation, car)
    if rental_days(reservation.start, reservation.end) >= 7:
        return base - percent_of(base, 10)
    return base
