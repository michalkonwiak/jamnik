"""Quota errors shared by the model evaluations."""


class RateLimited(Exception):
    """The provider is out of quota."""


def rate_limited(text: str) -> bool:
    flat = text.lower().replace(" ", "")
    return any(m in flat for m in ("hityour", "ratelimit", "usagelimit", '"api_error_status":429'))


def check_limit(text: str) -> None:
    if rate_limited(text):
        raise RateLimited(text[-200:])
