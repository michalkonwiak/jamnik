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
    return base + young_driver_surcharge(base, customer, reservation.start)


def age_on(birth: date, day: date) -> int:
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


def young_driver_surcharge(base: int, customer: Customer, start: date) -> int:
    return percent_of(base, 15) if age_on(customer.birth_date, start) < 25 else 0
