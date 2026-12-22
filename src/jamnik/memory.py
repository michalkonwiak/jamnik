"""What JAMNIK learns from the user, kept auditable and reversible.

An answer to a compiler question becomes a *candidate*. It reaches later compiles only once it
is *confirmed*: by the user (`jamnik memory confirm`), or because the same answer to the same
question came back. Every change is an event holding the row before and after it, so any
change can be reverted. A fact goes *stale*, and is not shown, when what it rests on changed:
the file it is pinned to (by hash), or a path, command, or identifier it named when it was
learned that the repository no longer has (`refs`).

Rows are scoped to one repository root, or to `user` for personal preferences that apply
everywhere. A query reads its own repository and the user scope, never another repository.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from enum import StrEnum

from jamnik import refs, store, trust
from jamnik.ir import Fact, Model
from jamnik.repo import Repo, query_terms

USER = "user"
RELEVANT = 5
# Values that look like credentials: provider key prefixes and long unbroken tokens.
SECRET_VALUE = re.compile(
    r"\b(?:sk-|ghp_|gho_|github_pat_|xox[abp]-|AKIA|AIza)[A-Za-z0-9_-]{8,}|[A-Za-z0-9+/_=-]{32,}"
)


class MemoryStatus(StrEnum):
    CANDIDATE = "candidate"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    FORGOTTEN = "forgotten"


class Memory(Model):
    id: int
    scope: str
    claim: str
    origin: str
    source: str | None
    pin: str | None
    status: MemoryStatus
    seen: int
    at: float
    # References the claim made that the repository had when it was learned (`refs`); None for
    # rows stored before references were recorded, until `listing` fills them in.
    refs: list[str] | None = None


class Event(Model):
    id: int
    at: float
    memory_id: int
    action: str
    before: Memory | None
    after: Memory


class MemoryRefused(ValueError):
    pass


_COLUMNS = "id, scope, claim, origin, source, pin, status, seen, at, refs"


def _row(r: tuple[object, ...]) -> Memory:
    row = dict(zip(_COLUMNS.split(", "), r, strict=True))
    row["refs"] = json.loads(str(row["refs"])) if row["refs"] is not None else None
    return Memory.model_validate(row)


def _refs(repo: Repo, claim: str, scope: str) -> list[str]:
    """What a repository fact names that exists now. Personal preferences name nothing."""
    if scope == USER:
        return []
    return [r for r in refs.mentioned(claim) if refs.exists(repo, r)]


def _home(repo: Repo) -> str:
    """Facts belong to the project, whichever checkout of it is read."""
    return str(trust.origin(repo.root))


def _scope(repo: Repo, user: bool) -> str:
    return USER if user else _home(repo)


def _get(memory_id: int, scopes: tuple[str, ...]) -> Memory:
    with store.connect() as conn:
        r = conn.execute(
            f"SELECT {_COLUMNS} FROM memory WHERE id = ? AND scope IN ({','.join('?' * len(scopes))})",
            (memory_id, *scopes),
        ).fetchone()
    if r is None:
        raise MemoryRefused(f"no memory #{memory_id} for this repository")
    return _row(r)


def _write(action: str, before: Memory | None, after: Memory) -> Memory:
    """Store `after` and log the change in one transaction."""
    with store.connect() as conn:
        if before is None:
            cur = conn.execute(
                "INSERT INTO memory (scope, claim, origin, source, pin, status, seen, at, refs)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    after.scope,
                    after.claim,
                    after.origin,
                    after.source,
                    after.pin,
                    after.status,
                    after.seen,
                    after.at,
                    json.dumps(after.refs) if after.refs is not None else None,
                ),
            )
            after = after.model_copy(update={"id": cur.lastrowid or 0})
        else:
            conn.execute(
                "UPDATE memory SET claim = ?, source = ?, pin = ?, status = ?, seen = ?, refs = ?"
                " WHERE id = ?",
                (
                    after.claim,
                    after.source,
                    after.pin,
                    after.status,
                    after.seen,
                    json.dumps(after.refs) if after.refs is not None else None,
                    after.id,
                ),
            )
        conn.execute(
            "INSERT INTO memory_events (at, scope, memory_id, action, before, after)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                time.time(),
                after.scope,
                after.id,
                action,
                before.model_dump_json() if before else None,
                after.model_dump_json(),
            ),
        )
    return after


def _check(claim: str) -> str:
    claim = " ".join(claim.split())
    if not claim:
        raise MemoryRefused("a memory needs a claim")
    if SECRET_VALUE.search(claim):
        raise MemoryRefused(
            "the claim looks like it contains a credential; memories never store one"
        )
    return claim


def _pin(repo: Repo, source: str | None) -> str | None:
    if source is None:
        return None
    text = repo.text(source)
    if text is None:
        raise MemoryRefused(f"{source} is not a readable file in this repository")
    return hashlib.sha256(text.encode()).hexdigest()


def _new(repo: Repo, claim: str, source: str | None, user: bool, origin: str, status: MemoryStatus):
    scope = _scope(repo, user)
    claim = _check(claim)
    memory = Memory(
        id=0,
        scope=scope,
        claim=claim,
        origin=origin,
        source=source,
        pin=_pin(repo, source),
        status=status,
        seen=1,
        at=time.time(),
        refs=_refs(repo, claim, scope),
    )
    return _write("add" if status is MemoryStatus.CONFIRMED else "suggest", None, memory)


def add(repo: Repo, claim: str, source: str | None = None, user: bool = False) -> Memory:
    """A fact the user states directly. It is confirmed at once."""
    return _new(repo, claim, source, user, "stated by the user", MemoryStatus.CONFIRMED)


def suggest(repo: Repo, claim: str, source: str | None = None, by: str = "an agent") -> Memory:
    """A fact someone other than the user proposes. It waits as a candidate for the user."""
    return _new(repo, claim, source, False, f"suggested by {by}", MemoryStatus.CANDIDATE)


def propose(repo: Repo, question: str, answer: str) -> Memory | None:
    """Record an answer to a compiler question as a candidate. The same answer to the same
    question a second time confirms it. Returns None for an answer that cannot be stored."""
    try:
        claim = _check(f"{question.rstrip('?')}? {answer}")
    except MemoryRefused:
        return None
    scope = _home(repo)
    with store.connect() as conn:
        r = conn.execute(
            f"SELECT {_COLUMNS} FROM memory WHERE scope = ? AND claim = ? AND status != ?",
            (scope, claim, MemoryStatus.FORGOTTEN),
        ).fetchone()
    if r is None:
        memory = Memory(
            id=0,
            scope=scope,
            claim=claim,
            origin=f"answer to: {question}",
            source=None,
            pin=None,
            status=MemoryStatus.CANDIDATE,
            seen=1,
            at=time.time(),
            refs=_refs(repo, claim, scope),
        )
        return _write("propose", None, memory)
    before = _row(r)
    if before.status is not MemoryStatus.CANDIDATE:
        return before
    after = before.model_copy(update={"seen": before.seen + 1, "status": MemoryStatus.CONFIRMED})
    return _write("promote: the same answer recurred", before, after)


def _set(repo: Repo, memory_id: int, status: MemoryStatus) -> Memory:
    before = _get(memory_id, (_home(repo), USER))
    if before.status is status:
        return before
    return _write(status.value, before, before.model_copy(update={"status": status}))


def confirm(repo: Repo, memory_id: int) -> Memory:
    return _set(repo, memory_id, MemoryStatus.CONFIRMED)


def reject(repo: Repo, memory_id: int) -> Memory:
    return _set(repo, memory_id, MemoryStatus.REJECTED)


def forget(repo: Repo, memory_id: int) -> Memory:
    return _set(repo, memory_id, MemoryStatus.FORGOTTEN)


def repin(repo: Repo, memory_id: int) -> Memory:
    """The user says a stale fact still holds: pin it to its file and to the references the
    repository has as it is now."""
    before = _get(memory_id, (_home(repo), USER))
    after = before.model_copy(
        update={
            "pin": _pin(repo, before.source),
            "refs": _refs(repo, before.claim, before.scope),
        }
    )
    return _write("repin", before, after)


def revert(repo: Repo, event_id: int) -> Memory:
    """Undo one event: restore the row as it was before it. Reverting a creation forgets it."""
    with store.connect() as conn:
        r = conn.execute(
            "SELECT before, after FROM memory_events WHERE id = ? AND scope IN (?, ?)",
            (event_id, _home(repo), USER),
        ).fetchone()
    if r is None:
        raise MemoryRefused(f"no memory event #{event_id} for this repository")
    after = Memory.model_validate_json(r[1])
    current = _get(after.id, (_home(repo), USER))
    target = (
        Memory.model_validate_json(r[0])
        if r[0]
        else current.model_copy(update={"status": MemoryStatus.FORGOTTEN})
    )
    return _write(f"revert #{event_id}", current, target)


def listing(repo: Repo, include_inactive: bool = False) -> list[Memory]:
    with store.connect() as conn:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM memory WHERE scope IN (?, ?) ORDER BY id",
            (_home(repo), USER),
        ).fetchall()
    out = [_backfill(repo, _row(r)) for r in rows]
    if include_inactive:
        return out
    return [m for m in out if m.status in (MemoryStatus.CANDIDATE, MemoryStatus.CONFIRMED)]


def events(repo: Repo, limit: int = 20) -> list[Event]:
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT id, at, memory_id, action, before, after FROM memory_events"
            " WHERE scope IN (?, ?) ORDER BY id DESC LIMIT ?",
            (_home(repo), USER, limit),
        ).fetchall()
    return [
        Event(
            id=r[0],
            at=r[1],
            memory_id=r[2],
            action=r[3],
            before=json.loads(r[4]) if r[4] else None,
            after=json.loads(r[5]),
        )
        for r in rows
    ]


def _backfill(repo: Repo, memory: Memory) -> Memory:
    """Record references for a row stored before they were kept, as of now. Not an event: it
    changes no claim and nothing a revert should restore."""
    if memory.refs is not None:
        return memory
    found = _refs(repo, memory.claim, memory.scope)
    with store.connect() as conn:
        conn.execute("UPDATE memory SET refs = ? WHERE id = ?", (json.dumps(found), memory.id))
    return memory.model_copy(update={"refs": found})


def staleness(repo: Repo, memory: Memory) -> str | None:
    """Why a fact no longer matches the repository, or None while it still does."""
    if memory.source is not None:
        text = repo.text(memory.source)
        if text is None:
            return f"{memory.source} no longer exists"
        if hashlib.sha256(text.encode()).hexdigest() != memory.pin:
            return f"{memory.source} changed since the fact was pinned"
    gone = [r for r in memory.refs or [] if not refs.exists(repo, r)]
    if gone:
        return f"the repository no longer has {', '.join(refs.describe(r) for r in gone[:3])}"
    return None


def is_stale(repo: Repo, memory: Memory) -> bool:
    return staleness(repo, memory) is not None


def relevant(repo: Repo, raw: str, k: int = RELEVANT) -> list[Fact]:
    """Confirmed, fresh memories that share words with the request, best first, as facts
    `M1`, `M2`, ... A compile cites them like any other fact."""
    query = set(query_terms(raw))
    scored: list[tuple[int, Memory]] = []
    for m in listing(repo):
        if m.status is MemoryStatus.CONFIRMED and not is_stale(repo, m):
            overlap = len(query & set(query_terms(m.claim)))
            if overlap:
                scored.append((overlap, m))
    scored.sort(key=lambda x: (-x[0], x[1].id))
    return [
        Fact(id=f"M{i}", claim=m.claim, source=m.source or f"memory #{m.id} ({m.origin})")
        for i, (_, m) in enumerate(scored[:k], 1)
    ]
