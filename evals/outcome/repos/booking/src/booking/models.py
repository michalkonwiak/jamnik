from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Room:
    id: str
    capacity: int
    rate_cents: int


@dataclass(frozen=True)
class Booking:
    room_id: str
    guest: str
    checkin: date
    checkout: date
    guests: int = 1

    @property
    def nights_count(self) -> int:
        return (self.checkout - self.checkin).days
