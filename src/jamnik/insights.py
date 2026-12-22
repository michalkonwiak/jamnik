"""What the recorded usage says beyond its totals: which runs stood out, what filled their
conversations, and what bought nothing. See ADR 0036.

Rules over the record, no model. An observation needs enough data behind it and names the runs it
rests on. A figure that is not from a CLI's report is worded "about". What cannot be told from the
record is left out, and `Insights` says how many runs could be read.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from statistics import median

from pydantic import Field

from jamnik import store
from jamnik.backends import Source
from jamnik.ir import Model
from jamnik.loop import STALLED
from jamnik.usage import (
    CHARS_PER_TOKEN,
    NOTABLE,
    OWN_ROLES,
    CallRole,
    ModelCall,
    UsageFilter,
    calls,
    repeats,
    short,
    total,
)


class InsightKind(StrEnum):
    COSTLY = "costly"
    NO_RESULT = "no_result"
    STALLED = "stalled"
    REPEATED = "repeated"
    SOURCE = "source"
    CACHE = "cache"
    OVERHEAD = "overhead"


class RunRef(Model):
    id: int
    repo: str


class Insight(Model):
    kind: InsightKind
    text: str
    rests_on: str = Field(description="Which record it comes from, and what it cannot tell")
    try_this: str | None = Field(description="Something in JAMNIK that acts on it, if there is")
    tokens: int = Field(description="How many tokens it is about")
    estimate: bool = Field(description="Whether that figure is worked out from sizes")
    runs: list[RunRef] = Field(description="The runs it rests on, largest first")


class Insights(Model):
    found: list[Insight]
    runs: int = Field(description="Runs in this period")
    itemised: int = Field(description="Of them, runs whose record lists what the agent did")


# Too few runs have no "usual". Three times the median is far enough from ordinary spread.
ENOUGH = 5
OUTLIER = 3
NOTABLE_READ = 5_000
SHOWN = 5


def _count(n: int, name: str) -> str:
    return f"{n} {name}{'' if n == 1 else 's'}"


def _refs(runs: Sequence[store.RunDetail], spent: dict[int, int]) -> list[RunRef]:
    ranked = sorted(runs, key=lambda r: -spent.get(r.id, 0))[:SHOWN]
    return [RunRef(id=r.id, repo=r.repo) for r in ranked]


def _costly(runs: list[store.RunDetail], spent: dict[int, int]) -> list[Insight]:
    """Runs far above others of their kind: the same mode and the same agent."""
    kinds: dict[tuple[str, str], list[store.RunDetail]] = {}
    for r in runs:
        if r.id in spent:
            kinds.setdefault((r.mode, r.agent), []).append(r)
    out: list[Insight] = []
    for (mode, agent), group in kinds.items():
        if len(group) < ENOUGH:
            continue
        usual = median(spent[r.id] for r in group)
        far = [r for r in group if spent[r.id] >= max(OUTLIER * usual, NOTABLE)]
        if not far:
            continue
        most = max(spent[r.id] for r in far)
        many = f"{len(far)} {mode} runs" if len(far) > 1 else f"One {mode} run"
        out.append(
            Insight(
                kind=InsightKind.COSTLY,
                text=f"{many} with {agent} used {OUTLIER} or more times the usual "
                f"{short(int(usual))} tokens, up to {short(most)}.",
                rests_on=f"The median of {len(group)} runs of the same mode and agent.",
                try_this="Open the run to see what filled it. A limit on the conversation stops "
                "the next one earlier.",
                tokens=sum(spent[r.id] for r in far),
                estimate=False,
                runs=_refs(far, spent),
            )
        )
    return out


def _no_result(runs: list[store.RunDetail], spent: dict[int, int]) -> list[Insight]:
    lost = [r for r in runs if r.id in spent and r.status in ("failed", "over_budget")]
    tokens = sum(spent[r.id] for r in lost)
    if tokens < NOTABLE:
        return []
    failed = sum(r.status == "failed" for r in lost)
    limited = len(lost) - failed
    parts = [
        f"{failed} failed" if failed else "",
        f"{limited} stopped at a limit" if limited else "",
    ]
    return [
        Insight(
            kind=InsightKind.NO_RESULT,
            text=f"{short(tokens)} tokens went into runs without a result: "
            f"{' and '.join(p for p in parts if p)}.",
            rests_on="The status of each run as it stands now.",
            try_this="A run that stopped at a limit can go on in the same session."
            if limited
            else None,
            tokens=tokens,
            estimate=False,
            runs=_refs(lost, spent),
        )
    ]


def _stalled(runs: list[store.RunDetail], found: list[ModelCall]) -> list[Insight]:
    """The last fix turn of a run JAMNIK ended because that turn had got nowhere."""
    stuck = [r for r in runs if r.note in STALLED]
    last = {c.run_id: total([c]).tokens for c in found if c.role is CallRole.FIX}
    spent = {r.id: last[r.id] for r in stuck if r.id in last}
    if not spent:
        return []
    turns = _count(len(spent), "fix turn")
    return [
        Insight(
            kind=InsightKind.STALLED,
            text=f"{turns} changed nothing the checks could see, for "
            f"{short(sum(spent.values()))} tokens.",
            rests_on="The files and the output of the failing checks before and after the turn. "
            "JAMNIK stopped these runs there.",
            try_this="Fewer fix rounds, or a request that says what the failing check expects.",
            tokens=sum(spent.values()),
            estimate=False,
            runs=_refs([r for r in stuck if r.id in spent], spent),
        )
    ]


def _repeated(did: dict[int, list[Source]], runs: list[store.RunDetail]) -> list[Insight]:
    extra: dict[int, int] = {}
    worst: tuple[int, str, int] = (0, "", 0)
    for run_id, actions in did.items():
        found = repeats(actions)
        if found:
            extra[run_id] = sum(r.extra_tokens for r in found)
            worst = max(worst, (found[0].extra_tokens, found[0].label, found[0].times))
    tokens = sum(extra.values())
    if tokens < NOTABLE_READ:
        return []
    where = f"{len(extra)} runs" if len(extra) > 1 else "one run"
    return [
        Insight(
            kind=InsightKind.REPEATED,
            text=f"The same content came back more than once in {where}: about {short(tokens)} "
            f"tokens. Most of all {worst[1]}, {worst[2]} times.",
            rests_on="Equal output of two steps in one run. An agent that shortened its "
            "conversation in between may have needed it again.",
            try_this=None,
            tokens=tokens,
            estimate=True,
            runs=_refs([r for r in runs if r.id in extra], extra),
        )
    ]


def _sources(did: dict[int, list[Source]], runs: list[store.RunDetail]) -> list[Insight]:
    """The single largest things that entered a conversation."""
    sized = sorted(
        (
            (a.chars // CHARS_PER_TOKEN, a.label, run_id)
            for run_id, acts in did.items()
            for a in acts
        ),
        reverse=True,
    )
    everything = sum(size for size, _, _ in sized)
    by_id = {r.id: r for r in runs}
    top: list[tuple[int, str, int]] = []
    for size, label, run_id in sized:
        if size >= NOTABLE_READ and label not in {t[1] for t in top}:
            top.append((size, label, run_id))
        if len(top) == 3:
            break
    if not top:
        return []
    tokens = sum(t[0] for t in top)
    named = "; ".join(f"{label}, about {short(size)}" for size, label, _ in top)
    return [
        Insight(
            kind=InsightKind.SOURCE,
            text=f"The largest single outputs agents read: {named}. That is {tokens * 100 // everything}% "
            "of all they read.",
            rests_on="The size of each output, at four characters a token. Every later model call "
            "in that conversation reads it again.",
            try_this="Name the part you mean in the request, or keep generated and lock files out "
            "of it.",
            tokens=tokens,
            estimate=True,
            runs=[RunRef(id=i, repo=by_id[i].repo) for i in dict.fromkeys(t[2] for t in top)],
        )
    ]


def _cache(found: list[ModelCall], runs: list[store.RunDetail]) -> list[Insight]:
    """How much input came from the provider's cache, and which later turns missed it."""
    out: list[Insight] = []
    by_id = {r.id: r for r in runs}
    for provider in sorted({c.provider for c in found}):
        said = [c for c in found if c.provider == provider and c.cached_input_tokens is not None]
        spent = total(said)
        if spent.input_tokens < NOTABLE:
            continue
        share = (spent.cached_input_tokens or 0) * 100 // spent.input_tokens
        turns: dict[int, list[ModelCall]] = {}
        for c in said:
            if c.run_id is not None and c.role not in OWN_ROLES:
                turns.setdefault(c.run_id, []).append(c)
        missed: dict[int, int] = {}
        for run_id, group in turns.items():
            for c in sorted(group, key=lambda c: c.at)[1:]:
                fresh = (c.input_tokens or 0) - (c.cached_input_tokens or 0)
                if fresh * 2 > (c.input_tokens or 0) and fresh >= NOTABLE_READ:
                    missed[run_id] = missed.get(run_id, 0) + fresh
        text = f"{share}% of the input {provider} read came from its cache."
        if missed:
            text += (
                f" In {_count(len(missed), 'run')} a later turn read most of "
                f"its conversation anew: {short(sum(missed.values()))} tokens."
            )
        out.append(
            Insight(
                kind=InsightKind.CACHE,
                text=text,
                rests_on=f"Cached and new input of {_count(len(said), 'call')}, as {provider} reported them.",
                try_this="Providers keep a cache for a short time. Follow up soon, or start a new "
                "run from the answer instead."
                if missed
                else None,
                tokens=sum(missed.values()) if missed else spent.cached_input_tokens or 0,
                estimate=False,
                runs=_refs([by_id[i] for i in missed if i in by_id], missed),
            )
        )
    return out


def _overhead(found: list[ModelCall], runs: list[store.RunDetail]) -> list[Insight]:
    own = [c for c in found if c.role in OWN_ROLES]
    everything = total(found).tokens
    if not everything:
        return []
    used = total(own).tokens
    spent: dict[int, int] = {}
    for c in own:
        if c.run_id is not None:
            spent[c.run_id] = spent.get(c.run_id, 0) + total([c]).tokens
    if used:
        reviews = sum(c.role is CallRole.REVIEW for c in own)
        plans = len(own) - reviews
        what = " and ".join(
            _count(n, name) for n, name in ((plans, "compile"), (reviews, "review")) if n
        )
        text = f"JAMNIK's own calls used {short(used)} tokens, {used * 100 / everything:.1f}% of all: {what}."
    else:
        text = "JAMNIK made no model call of its own."
    return [
        Insight(
            kind=InsightKind.OVERHEAD,
            text=text,
            rests_on="Calls recorded as compile or review. The text JAMNIK adds to an agent's "
            "prompt is part of the agent's input and is not counted here.",
            try_this="Compile offline, or keep the model review for risky changes."
            if used
            else None,
            tokens=used,
            estimate=False,
            runs=_refs([r for r in runs if r.id in spent], spent),
        )
    ]


def find(f: UsageFilter) -> Insights:
    found = calls(f)
    ids = {c.run_id for c in found if c.run_id is not None}
    runs = store.run_details(ids)
    spent: dict[int, int] = {}
    for c in found:
        if c.run_id is not None:
            spent[c.run_id] = spent.get(c.run_id, 0) + total([c]).tokens
    did = {r.id: [Source.model_validate(a) for a in r.actions] for r in runs if r.actions}
    return Insights(
        found=[
            *_costly(runs, spent),
            *_no_result(runs, spent),
            *_stalled(runs, found),
            *_repeated(did, runs),
            *_sources(did, runs),
            *_cache(found, runs),
            *_overhead(found, runs),
        ],
        runs=len(ids),
        itemised=len(did),
    )
