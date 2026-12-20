from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Car:
    plate: str
    category: str
    daily_rate: int


@dataclass(frozen=True)
class Customer:
    id: int
    email: str
    birth_date: date


@dataclass
class Reservation:
    id: int
    plate: str
    customer_id: int
    start: date
    end: date
    pickup_branch: str = "WAW"
    return_branch: str = "WAW"
    status: str = "active"
    notes: list[str] = field(default_factory=list)
