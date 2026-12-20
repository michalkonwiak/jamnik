from rental.models import Customer, Reservation


def confirmation(customer: Customer, reservation: Reservation, total: int) -> str:
    zl, gr = divmod(total, 100)
    return (
        f"To: {customer.email}\n"
        f"Reservation {reservation.id}: {reservation.plate} "
        f"from {reservation.start:%d.%m.%Y} to {reservation.end:%d.%m.%Y}.\n"
        f"Total: {zl},{gr:02d} zł"
    )
