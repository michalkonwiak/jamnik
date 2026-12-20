from datetime import date

from rental.fleet import available
from rental.models import Car, Reservation


class ReservationError(Exception):
    pass


class ReservationService:
    def __init__(self, cars: list[Car]) -> None:
        self.cars = {c.plate: c for c in cars}
        self._reservations: dict[int, Reservation] = {}
        self._next_id = 1

    def create(self, plate: str, customer_id: int, start: date, end: date) -> Reservation:
        if end < start:
            raise ReservationError("end before start")
        free = available([self.cars[plate]], list(self._reservations.values()), start, end)
        if not free:
            raise ReservationError(f"{plate} is not available")
        reservation = Reservation(self._next_id, plate, customer_id, start, end)
        self._reservations[reservation.id] = reservation
        self._next_id += 1
        return reservation

    def get(self, reservation_id: int) -> Reservation:
        return self._reservations[reservation_id]

    def all(self) -> list[Reservation]:
        return list(self._reservations.values())

    def delete(self, reservation_id: int) -> None:
        """Cancel the reservation. Records are never removed (ADR 0003)."""
        self._reservations[reservation_id].status = "cancelled"
