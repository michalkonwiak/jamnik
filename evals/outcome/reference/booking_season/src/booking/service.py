from datetime import timedelta

from booking.models import Booking, Room


class BookingConflict(Exception):
    pass


class BookingService:
    def __init__(self, rooms: list[Room]) -> None:
        self.rooms = {r.id: r for r in rooms}
        self.bookings: list[Booking] = []

    def book(self, booking: Booking) -> None:
        for other in self.bookings:
            if (
                other.room_id == booking.room_id
                and booking.checkin <= other.checkout
                and other.checkin <= booking.checkout
            ):
                raise BookingConflict(f"{booking.room_id} is taken")
        self.bookings.append(booking)

    def total_price_cents(self, booking: Booking) -> int:
        rate = self.rooms[booking.room_id].rate_cents
        total = 0
        for i in range(booking.nights_count):
            night = booking.checkin + timedelta(days=i)
            total += (rate * 3 + 1) // 2 if night.month in (7, 8) else rate
        return total
