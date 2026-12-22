"""How much a run may spend before JAMNIK stops it and asks. See ADR 0034.

Three limits, never added up or converted into each other:
- **tokens processed**: every token the run's model calls read or write, cached ones included. A
  guard against a session that runs away. Every run has one.
- **cost**: what the agent CLI itself estimates. Only when the user sets one.
- **context**: the size of the conversation, which every further call reads again. Only when the
  user sets one.

A proposal comes from the mode, the task, and the repository, or from what earlier runs like it
used once there are enough. It is JAMNIK's own figure and says nothing about a plan's limits.
What each limit can do depends on the CLI, and `holds` says so instead of promising.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from statistics import quantiles
from typing import Literal

from pydantic import Field

from jamnik import store
from jamnik.ir import Mode, Model, Risk, TaskSpec
from jamnik.repo import Repo

# Judgment from the few runs recorded so far (docs/TOKEN-AUDIT.md), not a measurement.
START = {
    Mode.ASK: 600_000,
    Mode.PLAN: 1_000_000,
    Mode.INVESTIGATE: 1_500_000,
    Mode.REVIEW: 1_500_000,
    Mode.IMPLEMENT: 2_000_000,
    Mode.VERIFY: 1,  # calls no model
    Mode.AUTOPILOT: 4_000_000,
}
SMALL_REPO, LARGE_REPO = 200, 3_000
BROAD_TASK = 5
ENOUGH_RUNS = 5
HEADROOM = 1.5
# History moves the figure, but a few odd runs must not switch the guard off or make it useless.
FLOOR, CEILING = 0.25, 3.0


class Caps(Model):
    """The most the user lets any run have, by default. A choice for one run goes past it."""

    max_tokens: int | None = Field(default=None, gt=0)
    max_usd: float | None = Field(default=None, gt=0)
    max_context: int | None = Field(default=None, ge=20_000)


class Stop(StrEnum):
    INSIDE = "inside"  # in the middle of a turn
    BETWEEN = "between"  # when a turn ends, so one turn can go past it
    CLI = "cli"  # the CLI acts on it itself, in its own way
    NEVER = "never"  # the CLI does not report what this limit is about


class Hold(Model):
    limit: Literal["tokens", "usd", "context"]
    stop: Stop
    says: str


HOLDS: dict[str, tuple[Hold, ...]] = {
    "claude": (
        Hold(
            limit="tokens",
            stop=Stop.INSIDE,
            says="JAMNIK stops Claude Code in the middle of a turn, at the first tool result past "
            "the limit.",
        ),
        Hold(
            limit="usd",
            stop=Stop.CLI,
            says="Claude Code stops itself at this cost, by its own estimate.",
        ),
        Hold(
            limit="context",
            stop=Stop.INSIDE,
            says="JAMNIK stops Claude Code in the middle of a turn once the conversation is this "
            "large.",
        ),
    ),
    "codex": (
        Hold(
            limit="tokens",
            stop=Stop.BETWEEN,
            says="Codex reports tokens when a turn ends, so one turn can go past the limit. No "
            "further turn starts after that.",
        ),
        Hold(
            limit="usd",
            stop=Stop.NEVER,
            says="Codex reports no cost, so a cost limit cannot be applied to it.",
        ),
        Hold(
            limit="context",
            stop=Stop.CLI,
            says="Codex summarizes its own conversation at this size and goes on.",
        ),
    ),
}


class Budget(Model):
    tokens: int
    usd: float | None
    context: int | None
    basis: list[str] = Field(description="Where the token figure comes from, in order")
    runs: int = Field(description="Earlier runs behind it; 0: an estimate")
    holds: list[Hold] = Field(description="What the agent CLI lets each limit do")
    problem: str | None = Field(description="Why a run cannot start with these limits")


def _short(tokens: float) -> str:
    return f"{tokens / 1_000_000:.3g}M" if tokens >= 1_000_000 else f"{tokens / 1000:.3g}k"


def _rounded(tokens: float) -> int:
    step = 50_000 if tokens < 1_000_000 else 100_000
    return max(step, round(tokens / step) * step)


def _estimate(
    mode: Mode, repo: Repo, spec: TaskSpec | None, effort: str | None
) -> tuple[float, list[str]]:
    tokens = float(START[mode])
    basis = [f"{_short(tokens)}: JAMNIK's starting figure for this mode"]

    def scale(by: float, why: str) -> None:
        nonlocal tokens
        tokens *= by
        basis.append(f"x{by:g}: {why}")

    files = len(repo.files)
    if files <= SMALL_REPO:
        scale(0.75, f"a small project, {files} files")
    elif files >= LARGE_REPO:
        scale(1.5, f"a large project, {files} files or more")
    if spec and spec.risk is Risk.HIGH and spec.mode in (Mode.IMPLEMENT, Mode.AUTOPILOT):
        scale(1.5, "a high-risk change, which takes more checking")
    if spec and len(spec.requirements) >= BROAD_TASK:
        scale(1.25, f"{len(spec.requirements)} separate requirements")
    if effort in ("high", "xhigh", "max"):
        scale(1.25, f"{effort} reasoning effort")
    return tokens, basis


def _usual(spent: Sequence[int]) -> float:
    """What nine in ten earlier runs stayed under."""
    return quantiles(spent, n=10, method="inclusive")[-1]


def propose(
    mode: Mode,
    provider: str,
    repo: Repo,
    spec: TaskSpec | None = None,
    effort: str | None = None,
    caps: Caps | None = None,
    chosen: Caps | None = None,
) -> Budget:
    """The limits of one run. What the user chose for it stands; the rest is proposed, and never
    above the user's own caps."""
    caps, chosen = caps or Caps(), chosen or Caps()
    holds = list(HOLDS.get(provider, ()))
    tokens, basis = _estimate(mode, repo, spec, effort)
    runs = 0
    if mode is not Mode.VERIFY:
        spent = store.run_tokens(mode, provider, repo.root)
        if len(spent) >= ENOUGH_RUNS:
            runs = len(spent)
            floor, ceiling = FLOOR * START[mode], CEILING * START[mode]
            tokens = min(max(_usual(spent) * HEADROOM, floor), ceiling)
            basis = [
                f"{_short(_usual(spent))}: nine in ten of the last {runs} runs like this here "
                "stayed under it",
                f"x{HEADROOM:g}: headroom",
            ]
            if tokens in (floor, ceiling):
                basis.append(f"{_short(tokens)}: as far as history may move the figure")
        tokens = _rounded(tokens)
    if caps.max_tokens is not None and caps.max_tokens < tokens:
        tokens = caps.max_tokens
        basis.append(f"{_short(tokens)}: your own limit for every run")
    if chosen.max_tokens is not None:
        tokens, basis, runs = chosen.max_tokens, ["Chosen for this run"], 0
    usd = chosen.max_usd if chosen.max_usd is not None else caps.max_usd
    context = chosen.max_context if chosen.max_context is not None else caps.max_context
    problem = None
    if usd is not None and mode is not Mode.VERIFY:
        problem = next((h.says for h in holds if h.limit == "usd" and h.stop is Stop.NEVER), None)
    return Budget(
        tokens=int(tokens),
        usd=usd,
        context=context,
        basis=basis,
        runs=runs,
        holds=holds,
        problem=problem,
    )
