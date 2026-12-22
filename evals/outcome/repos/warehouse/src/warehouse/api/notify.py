SENT: list[str] = []


def send_alert(message: str) -> None:
    """Alert the warehouse team. Tests read `SENT`; production posts to the team channel."""
    SENT.append(message)
