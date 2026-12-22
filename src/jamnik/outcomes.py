"""What headless runs did for a repository, from its own checkpoints: how often the repository's
checks caught the agent's work, what the user kept, and what it cost. Local only; nothing is
sent anywhere. "Caught" means a check refuted a turn's work, not that the work had a bug the
checks could not see."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from jamnik.loop import Closed, RunState, Status


@dataclass(frozen=True)
class Outcomes:
    runs: int
    statuses: dict[str, int]
    fixed_before_review: int  # verified after at least one refuted round
    stopped: int  # ended refuted: the change never reached the user's tree
    fix_turns: int
    taken: int
    dropped: int
    verified_but_dropped: int  # the user disagreed with a verified result
    tokens: int
    cost_usd: float
    agent_seconds: float

    @property
    def caught(self) -> int:
        return self.fixed_before_review + self.stopped


def summarize(states: list[RunState]) -> Outcomes:
    finished = [s for s in states if s.status is not Status.RUNNING]
    return Outcomes(
        runs=len(states),
        statuses=dict(Counter(str(s.status) for s in states)),
        fixed_before_review=sum(s.status is Status.VERIFIED and s.rounds > 0 for s in finished),
        stopped=sum(s.status is Status.REFUTED for s in finished),
        fix_turns=sum(s.rounds for s in states),
        taken=sum(s.closed is Closed.TAKEN for s in states),
        dropped=sum(s.closed is Closed.DROPPED for s in states),
        verified_but_dropped=sum(
            s.status is Status.VERIFIED and s.closed is Closed.DROPPED for s in states
        ),
        tokens=sum(s.tokens for s in states),
        cost_usd=sum(s.cost_usd for s in states),
        agent_seconds=sum(s.agent_seconds for s in states),
    )
