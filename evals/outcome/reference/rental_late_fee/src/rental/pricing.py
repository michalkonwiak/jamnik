from datetime import date

from rental.models import Car, Customer, Reservation
from rental.money import percent_of


def rental_days(start: date, end: date) -> int:
    return (end - start).days + 1


def base_price(reservation: Reservation, car: Car) -> int:
    return rental_days(reservation.start, reservation.end) * car.daily_rate


def quote(reservation: Reservation, car: Car, customer: Customer) -> int:
    """Total price in grosze for a reservation."""
    return base_price(reservation, car)


def late_return_fee(reservation: Reservation, car: Car, returned_on: date) -> int:
    late_days = max((returned_on - reservation.end).days, 0)
    return late_days * percent_of(car.daily_rate, 120)
