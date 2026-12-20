from datetime import date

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
        return booking.nights_count * self.rooms[booking.room_id].rate_cents

    def refund_cents(self, booking: Booking, cancelled_on: date) -> int:
        total = self.total_price_cents(booking)
        days = (booking.checkin - cancelled_on).days
        if days >= 7:
            return total
        if days >= 2:
            return (total + 1) // 2
        return 0
