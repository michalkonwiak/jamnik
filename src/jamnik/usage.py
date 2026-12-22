"""What model work cost, from the calls JAMNIK recorded: tokens, time, and money by period,
model, project, and task, and what that bought (changes verified, taken, dropped).

Every number was reported by the agent CLI that made the call. A count the CLI does not report
is None, not zero. Cost is the CLI's own estimate at API prices, which is not what a
subscription bills. Nothing is priced here, because JAMNIK has no official price list to read.

Two parties spend tokens. `implement` and `fix` are the agent's turns; `compile` and `review` are
calls JAMNIK makes for itself. Reports keep them apart.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import Field

from jamnik import store
from jamnik.backends import TOKEN_FIELDS
from jamnik.ir import Model


class CallRole(StrEnum):
    COMPILE = "compile"
    IMPLEMENT = "implement"
    FIX = "fix"
    REVIEW = "review"


OWN_ROLES = {CallRole.COMPILE, CallRole.REVIEW}


class Bucket(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


class ModelCall(Model):
    id: int
    at: float
    repo: str
    run_id: int | None
    compile_id: int | None
    role: CallRole
    provider: str
    model: str | None = Field(description="What JAMNIK asked for; null: the CLI's default")
    effort: str | None
    reported: list[str] = Field(description="Models the CLI said it used; empty: it did not say")
    input_tokens: int | None = Field(description="Every input token, cached ones included")
    output_tokens: int | None
    cached_input_tokens: int | None
    cache_write_tokens: int | None
    reasoning_tokens: int | None
    cost_usd: float | None
    seconds: float
    ok: bool


class Totals(Model):
    calls: int
    failed: int
    tokens: int = Field(description="Input and output; cached and reasoning are parts of them")
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int | None
    cache_write_tokens: int | None
    reasoning_tokens: int | None
    cost_usd: float | None = Field(description="Sum of the CLIs' estimates; null: none reported")
    calls_without_cost: int
    seconds: float


class RoleUsage(Model):
    role: CallRole
    own: bool = Field(description="A call JAMNIK made for itself, not the agent's turn")
    totals: Totals


class ModelUsage(Model):
    provider: str
    model: str | None
    confirmed: bool = Field(description="The CLI reported this model, rather than only being asked")
    totals: Totals


class ProjectUsage(Model):
    repo: str
    name: str
    totals: Totals


class Period(Model):
    start: float
    label: str
    totals: Totals
    own_tokens: int = Field(description="Tokens of JAMNIK's own calls (compile and review)")


class TaskUsage(Model):
    repo: str
    run_id: int | None = Field(description="null: compiled, never run")
    compile_id: int | None
    intent: str | None
    status: str | None
    closed: str | None
    rounds: int
    at: float
    totals: Totals


class Workflow(Model):
    """Runs that share a provider, model, effort, and level, and how they ended."""

    provider: str
    model: str | None
    effort: str | None
    level: str | None
    runs: int
    verified: int
    first_pass: int = Field(description="Verified without a fix turn")
    taken: int
    dropped: int
    tokens_per_run: int


class Delivery(Model):
    runs: int
    verified: int
    taken: int
    dropped: int
    fix_turns: int
    # Everything spent in the period, failed and dropped work included, per change taken.
    tokens_per_taken: int | None
    cost_per_taken: float | None
    seconds_per_taken: float | None


class UsageFilter(Model):
    since: float | None = Field(default=None, description="Unix seconds; null: from the start")
    until: float | None = None
    repo: str | None = None
    provider: str | None = None
    model: str | None = Field(default=None, description="As `ModelUsage.model` names it")
    role: CallRole | None = None


class UsageReport(Model):
    totals: Totals
    previous: Totals | None = Field(
        description="The period of equal length before this one; null when it was not fully recorded"
    )
    periods: list[Period]
    by_role: list[RoleUsage]
    by_model: list[ModelUsage]
    by_project: list[ProjectUsage]
    tasks: list[TaskUsage]
    workflows: list[Workflow]
    delivery: Delivery
    first_call: float | None = Field(description="When recording began on this machine")


def _call(row: tuple[Any, ...]) -> ModelCall:
    names = ("id", *(c.strip() for c in store.CALL_COLUMNS.split(",")))
    values = dict(zip(names, row, strict=True))
    return ModelCall.model_validate(values | {"reported": json.loads(values["reported"])})


def used_model(call: ModelCall) -> str | None:
    return call.reported[0] if call.reported else call.model


def calls(f: UsageFilter) -> list[ModelCall]:
    clauses = {
        "at >= ?": f.since,
        "at < ?": f.until,
        "repo = ?": f.repo,
        "provider = ?": f.provider,
        "role = ?": f.role,
    }
    used = {c: v for c, v in clauses.items() if v is not None}
    found = [_call(r) for r in store.calls(" AND ".join(used) or "1", tuple(used.values()))]
    return [c for c in found if f.model is None or used_model(c) == f.model]


def task_calls(run_id: int | None, compile_id: int | None) -> list[ModelCall]:
    """The calls of one task: its run's turns and the compile the run came from."""
    return [
        _call(r)
        for r in store.calls(
            "run_id = ? OR (compile_id = ? AND role = 'compile')", (run_id, compile_id)
        )
    ]


def total(group: Iterable[ModelCall]) -> Totals:
    group = list(group)

    def add(name: str) -> int | None:
        known = [v for c in group if (v := getattr(c, name)) is not None]
        return sum(known) if known else None

    sums = {name: add(name) for name in TOKEN_FIELDS}
    given, produced = sums.pop("input_tokens") or 0, sums.pop("output_tokens") or 0
    costs = [c.cost_usd for c in group if c.cost_usd is not None]
    return Totals(
        calls=len(group),
        failed=sum(not c.ok for c in group),
        tokens=given + produced,
        input_tokens=given,
        output_tokens=produced,
        cached_input_tokens=sums["cached_input_tokens"],
        cache_write_tokens=sums["cache_write_tokens"],
        reasoning_tokens=sums["reasoning_tokens"],
        cost_usd=sum(costs) if costs else None,
        calls_without_cost=len(group) - len(costs),
        seconds=sum(c.seconds for c in group),
    )


def _grouped[K](
    items: Iterable[ModelCall], key: Callable[[ModelCall], K]
) -> dict[K, list[ModelCall]]:
    out: dict[K, list[ModelCall]] = {}
    for item in items:
        out.setdefault(key(item), []).append(item)
    return out


def _start(at: float, bucket: Bucket) -> datetime:
    day = datetime.fromtimestamp(at).replace(hour=0, minute=0, second=0, microsecond=0)
    if bucket is Bucket.WEEK:
        return day - timedelta(days=day.weekday())
    return day.replace(day=1) if bucket is Bucket.MONTH else day


def _next(start: datetime, bucket: Bucket) -> datetime:
    if bucket is Bucket.MONTH:
        return (start + timedelta(days=32)).replace(day=1)
    return start + timedelta(days=7 if bucket is Bucket.WEEK else 1)


def _periods(
    found: list[ModelCall], bucket: Bucket, f: UsageFilter, now: float, first: float
) -> list[Period]:
    """Every period in the range in local time, the empty ones too, so a gap shows as a gap.
    Time before recording began is left out: nothing is known about it."""
    if not found:
        return []
    groups = _grouped(found, lambda c: _start(c.at, bucket))
    at = _start(max(f.since, first) if f.since is not None else found[0].at, bucket)
    end = _start(min(f.until - 1, now) if f.until is not None else now, bucket)
    out: list[Period] = []
    while at <= end:
        group = groups.get(at, [])
        out.append(
            Period(
                start=at.timestamp(),
                label=at.strftime("%b %Y" if bucket is Bucket.MONTH else "%b %-d"),
                totals=total(group),
                own_tokens=total(c for c in group if c.role in OWN_ROLES).tokens,
            )
        )
        at = _next(at, bucket)
    return out


def _tasks(found: list[ModelCall], runs: dict[int, store.RunFacts]) -> list[TaskUsage]:
    """One entry per run, with the compile it came from; a compile that never ran is its own."""
    ran = {c.compile_id: c.run_id for c in found if c.run_id is not None}

    def key(c: ModelCall) -> tuple[int | None, int | None]:
        run_id = c.run_id if c.run_id is not None else ran.get(c.compile_id)
        return (run_id, None if run_id is not None else c.compile_id)

    out: list[TaskUsage] = []
    intents = store.intents({c.compile_id for c in found if c.compile_id is not None})
    for (run_id, _), group in _grouped(found, key).items():
        facts = runs.get(run_id) if run_id is not None else None
        compile_id = group[-1].compile_id
        out.append(
            TaskUsage(
                repo=group[0].repo,
                run_id=run_id,
                compile_id=compile_id,
                intent=intents.get(compile_id) if compile_id is not None else None,
                status=facts.status if facts else None,
                closed=facts.closed if facts else None,
                rounds=facts.rounds if facts else 0,
                at=group[-1].at,
                totals=total(group),
            )
        )
    return sorted(out, key=lambda t: -t.at)


def _workflows(found: list[ModelCall], runs: dict[int, store.RunFacts]) -> list[Workflow]:
    by_run = {i: g for i, g in _grouped(found, lambda c: c.run_id).items() if i in runs}
    groups: dict[tuple[str, str | None, str | None, str | None], list[int]] = {}
    for run_id, group in by_run.items():
        # The implementing call decides which model the run counts for.
        lead = next((c for c in group if c.role is CallRole.IMPLEMENT), group[0])
        level = runs[run_id].level
        groups.setdefault((lead.provider, used_model(lead), lead.effort, level), []).append(run_id)
    out: list[Workflow] = []
    for (provider, model, effort, level), ids in groups.items():
        facts = [runs[i] for i in ids]
        done = [r for r in facts if r.status == "verified"]
        out.append(
            Workflow(
                provider=provider,
                model=model,
                effort=effort,
                level=level,
                runs=len(ids),
                verified=len(done),
                first_pass=sum(r.rounds == 0 for r in done),
                taken=sum(r.closed == "taken" for r in facts),
                dropped=sum(r.closed == "dropped" for r in facts),
                tokens_per_run=sum(total(by_run[i]).tokens for i in ids) // len(ids),
            )
        )
    return sorted(out, key=lambda w: -w.runs)


def _delivery(found: list[ModelCall], runs: dict[int, store.RunFacts]) -> Delivery:
    spent = total(found)
    taken = sum(r.closed == "taken" for r in runs.values())
    return Delivery(
        runs=len(runs),
        verified=sum(r.status == "verified" for r in runs.values()),
        taken=taken,
        dropped=sum(r.closed == "dropped" for r in runs.values()),
        fix_turns=sum(c.role is CallRole.FIX for c in found),
        tokens_per_taken=spent.tokens // taken if taken else None,
        cost_per_taken=(
            spent.cost_usd / taken
            if taken and spent.cost_usd is not None and not spent.calls_without_cost
            else None
        ),
        seconds_per_taken=spent.seconds / taken if taken else None,
    )


def report(f: UsageFilter, bucket: Bucket = Bucket.DAY) -> UsageReport:
    now = datetime.now().timestamp()
    found = calls(f)
    recorded = store.calls("at = (SELECT MIN(at) FROM calls)")
    first = _call(recorded[0]).at if recorded else None
    previous = None
    length = min(f.until or now, now) - f.since if f.since is not None else 0
    # A period recorded only in part would make any change look like growth.
    if f.since is not None and first is not None and first <= f.since - length:
        earlier = {"since": f.since - length, "until": f.since}
        previous = total(calls(f.model_copy(update=earlier)))
    runs = store.run_facts({c.run_id for c in found if c.run_id is not None})

    def ranked[T: ModelUsage | ProjectUsage](rows: list[T]) -> list[T]:
        return sorted(rows, key=lambda r: -r.totals.tokens)

    return UsageReport(
        totals=total(found),
        previous=previous,
        periods=_periods(found, bucket, f, now, first or now),
        by_role=[
            RoleUsage(role=role, own=role in OWN_ROLES, totals=total(group))
            for role in CallRole
            if (group := [c for c in found if c.role is role])
        ],
        by_model=ranked(
            [
                ModelUsage(provider=p, model=m, confirmed=known, totals=total(g))
                for (p, m, known), g in _grouped(
                    found, lambda c: (c.provider, used_model(c), bool(c.reported))
                ).items()
            ]
        ),
        by_project=ranked(
            [
                ProjectUsage(repo=repo, name=Path(repo).name, totals=total(g))
                for repo, g in _grouped(found, lambda c: c.repo).items()
            ]
        ),
        tasks=_tasks(found, runs),
        workflows=_workflows(found, runs),
        delivery=_delivery(found, runs),
        first_call=first,
    )


def export(f: UsageFilter, suffix: str) -> str:
    """The recorded calls as CSV or JSON, one per call. Requests and code are not included."""
    rows = [c.model_dump(mode="json") for c in calls(f)]
    if suffix == ".json":
        return json.dumps(rows, indent=2) + "\n"
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(ModelCall.model_fields))
    writer.writeheader()
    for row in rows:
        writer.writerow(row | {"reported": " ".join(row["reported"])})
    return out.getvalue()
