"""Quota errors shared by the model evaluations."""


class RateLimited(Exception):
    """The provider is out of quota."""


def rate_limited(text: str) -> bool:
    flat = text.lower().replace(" ", "")
    return any(m in flat for m in ("hityour", "ratelimit", "usagelimit", '"api_error_status":429'))


def check_limit(text: str) -> None:
    if rate_limited(text):
        raise RateLimited(text[-200:])


BUDGET_ENV = "JAMNIK_LLM_BUDGET"


class BudgetError(Exception):
    """A model-backed evaluation was not approved, or not approved for this many calls."""


def require_budget(planned_calls: int, workers: int, env: dict[str, str]) -> None:
    """Gate every model-backed evaluation (docs/RESOURCE-POLICY.md).

    The user approves a run by setting JAMNIK_LLM_BUDGET to the most model calls it may make.
    `planned_calls` is an upper bound, retries and clarifications included. Model calls run
    one at a time.
    """
    if workers != 1:
        raise BudgetError(f"model calls run sequentially; got --workers {workers}")
    raw = env.get(BUDGET_ENV, "")
    budget = int(raw) if raw.isdigit() else 0
    if planned_calls > budget:
        raise BudgetError(
            f"this run may make up to {planned_calls} model calls but {BUDGET_ENV}={raw or 'unset'}. "
            f"Model-backed evaluations need the user's approval: set {BUDGET_ENV} to the approved "
            "number of calls."
        )
