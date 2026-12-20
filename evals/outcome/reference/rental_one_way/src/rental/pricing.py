from datetime import date

from rental.models import Car, Customer, Reservation

# Late returns are charged 50% of the daily rate for every started day.


def rental_days(start: date, end: date) -> int:
    return (end - start).days + 1


def base_price(reservation: Reservation, car: Car) -> int:
    return rental_days(reservation.start, reservation.end) * car.daily_rate


def quote(reservation: Reservation, car: Car, customer: Customer) -> int:
    """Total price in grosze for a reservation."""
    one_way = 15000 if reservation.return_branch != reservation.pickup_branch else 0
    return base_price(reservation, car) + one_way
