"""Local compile history in SQLite. Rows are keyed by repository root so one project's
requests never surface in another project's queries."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jamnik.backends import Usage
from jamnik.ir import TaskSpec

SCHEMA = """
CREATE TABLE IF NOT EXISTS compiles (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    repo TEXT NOT NULL,
    backend TEXT NOT NULL,
    model TEXT,
    raw TEXT NOT NULL,
    spec TEXT NOT NULL,
    ready INTEGER NOT NULL,
    seconds REAL,
    cost_usd REAL
);
CREATE INDEX IF NOT EXISTS compiles_repo_at ON compiles (repo, at);
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    repo TEXT NOT NULL,
    compile_id INTEGER NOT NULL REFERENCES compiles (id),
    refuted INTEGER NOT NULL,
    bundle TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS evidence_repo_at ON evidence (repo, at);
CREATE TABLE IF NOT EXISTS projects (
    root TEXT PRIMARY KEY,
    at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    repo TEXT NOT NULL,
    status TEXT NOT NULL,
    state TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_repo_at ON runs (repo, at);
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY,
    scope TEXT NOT NULL,
    claim TEXT NOT NULL,
    origin TEXT NOT NULL,
    source TEXT,
    pin TEXT,
    status TEXT NOT NULL,
    seen INTEGER NOT NULL DEFAULT 1,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS memory_scope ON memory (scope, status);
CREATE TABLE IF NOT EXISTS memory_events (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    scope TEXT NOT NULL,
    memory_id INTEGER NOT NULL REFERENCES memory (id),
    action TEXT NOT NULL,
    before TEXT,
    after TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    scope TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    repo TEXT NOT NULL,
    run_id INTEGER,
    compile_id INTEGER,
    role TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    effort TEXT,
    reported TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cached_input_tokens INTEGER,
    cache_write_tokens INTEGER,
    reasoning_tokens INTEGER,
    cost_usd REAL,
    seconds REAL NOT NULL,
    ok INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS calls_at ON calls (at);
CREATE INDEX IF NOT EXISTS calls_run ON calls (run_id);
CREATE TABLE IF NOT EXISTS check_times (
    repo TEXT NOT NULL,
    command TEXT NOT NULL,
    seconds REAL NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (repo, command)
);
CREATE TABLE IF NOT EXISTS outlines (
    repo TEXT NOT NULL,
    path TEXT NOT NULL,
    stamp TEXT NOT NULL,
    outline TEXT NOT NULL,
    PRIMARY KEY (repo, path)
);
"""


def db_path() -> Path:
    home = os.environ.get("JAMNIK_HOME")
    base = Path(home) if home else Path.home() / ".local" / "state" / "jamnik"
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    return base / "jamnik.db"


def connect() -> sqlite3.Connection:
    """The history holds the user's requests and agent output, so only the user may read it.
    Permissions are tightened on every open, which also fixes stores made before this rule."""
    path = db_path()
    path.parent.chmod(0o700)
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


# Columns added after a table first shipped: (table, column, declaration).
MIGRATIONS = (
    ("memory", "refs", "TEXT"),
    ("calls", "requests", "INTEGER"),
    ("calls", "peak_context", "INTEGER"),
)


def _migrate(conn: sqlite3.Connection) -> None:
    for table, column, declaration in MIGRATIONS:
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


@dataclass(frozen=True)
class Entry:
    id: int
    at: float
    backend: str
    spec: TaskSpec
    seconds: float | None
    cost_usd: float | None


def record(
    repo: Path,
    backend: str,
    model: str | None,
    spec: TaskSpec,
    usage: Usage | None,
    effort: str | None = None,
) -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO compiles (at, repo, backend, model, raw, spec, ready, seconds, cost_usd)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                time.time(),
                str(repo),
                backend,
                model,
                spec.raw,
                spec.model_dump_json(),
                int(spec.ready),
                usage.seconds if usage else None,
                usage.cost_usd if usage else None,
            ),
        )
        compile_id = cur.lastrowid or 0
    if usage and backend != "offline":
        record_call(repo, "compile", backend, model, effort, usage, compile_id=compile_id)
    return compile_id


CALL_COLUMNS = (
    "at, repo, run_id, compile_id, role, provider, model, effort, reported, input_tokens,"
    " output_tokens, cached_input_tokens, cache_write_tokens, reasoning_tokens, cost_usd,"
    " seconds, ok, requests, peak_context"
)


def record_call(
    repo: Path,
    role: str,
    provider: str,
    model: str | None,
    effort: str | None,
    usage: Usage,
    *,
    ok: bool = True,
    run_id: int | None = None,
    compile_id: int | None = None,
) -> None:
    """One model call, as its CLI reported it. `model` is what JAMNIK asked for; the models the
    CLI said it used are kept apart, so neither can pass for the other."""
    with connect() as conn:
        conn.execute(
            f"INSERT INTO calls ({CALL_COLUMNS}) VALUES ({', '.join('?' * 19)})",
            (
                time.time(),
                str(repo),
                run_id,
                compile_id,
                role,
                provider,
                model,
                effort,
                json.dumps(usage.models),
                usage.input_tokens,
                usage.output_tokens,
                usage.cached_input_tokens,
                usage.cache_write_tokens,
                usage.reasoning_tokens,
                usage.cost_usd,
                usage.seconds,
                int(ok),
                usage.requests,
                usage.peak_context,
            ),
        )


def calls(where: str = "1", params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    """Call rows, oldest first: id, then CALL_COLUMNS. `where` is JAMNIK's own SQL, never input."""
    with connect() as conn:
        return conn.execute(
            f"SELECT id, {CALL_COLUMNS} FROM calls WHERE {where} ORDER BY at, id", params
        ).fetchall()


def setting(scope: str) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE scope = ?", (scope,)).fetchone()
    return row[0] if row else None


def save_setting(scope: str, value: str) -> None:
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO settings (scope, value) VALUES (?, ?)", (scope, value))


def recent(repo: Path, limit: int = 10) -> list[Entry]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, at, backend, spec, seconds, cost_usd FROM compiles"
            " WHERE repo = ? ORDER BY at DESC LIMIT ?",
            (str(repo), limit),
        ).fetchall()
    return [
        Entry(
            id=r[0],
            at=r[1],
            backend=r[2],
            spec=TaskSpec.model_validate_json(r[3]),
            seconds=r[4],
            cost_usd=r[5],
        )
        for r in rows
    ]


def outlines(repo: Path) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Cached symbol outlines for a repository: path -> (stamp, outline)."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT path, stamp, outline FROM outlines WHERE repo = ?", (str(repo),)
        ).fetchall()
    return {r[0]: (r[1], tuple(json.loads(r[2]))) for r in rows}


def save_outlines(repo: Path, fresh: dict[str, tuple[str, tuple[str, ...]]]) -> None:
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO outlines (repo, path, stamp, outline) VALUES (?, ?, ?, ?)",
            [(str(repo), p, stamp, json.dumps(o)) for p, (stamp, o) in fresh.items()],
        )


def save_evidence(repo: Path, compile_id: int, refuted: bool, bundle_json: str) -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO evidence (at, repo, compile_id, refuted, bundle) VALUES (?, ?, ?, ?, ?)",
            (time.time(), str(repo), compile_id, int(refuted), bundle_json),
        )
        return cur.lastrowid or 0


def record_check_time(repo: Path, command: str, seconds: float) -> None:
    """How long the full run of a check command last took in this repository."""
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO check_times (repo, command, seconds, at) VALUES (?, ?, ?, ?)",
            (str(repo), command, seconds, time.time()),
        )


def check_time(repo: Path, command: str) -> float | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT seconds FROM check_times WHERE repo = ? AND command = ?", (str(repo), command)
        ).fetchone()
    return float(row[0]) if row else None


def evidence(repo: Path, limit: int = 10) -> list[str]:
    """Evidence bundles for a repository as JSON, newest first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT bundle FROM evidence WHERE repo = ? ORDER BY at DESC LIMIT ?",
            (str(repo), limit),
        ).fetchall()
    return [r[0] for r in rows]


def entry(repo: Path, compile_id: int) -> Entry | None:
    """One compile of this repository. Ids from another repository read as None."""
    with connect() as conn:
        r = conn.execute(
            "SELECT id, at, backend, spec, seconds, cost_usd FROM compiles"
            " WHERE repo = ? AND id = ?",
            (str(repo), compile_id),
        ).fetchone()
    if r is None:
        return None
    return Entry(
        id=r[0],
        at=r[1],
        backend=r[2],
        spec=TaskSpec.model_validate_json(r[3]),
        seconds=r[4],
        cost_usd=r[5],
    )


def target(repo: Path, compile_id: int | None) -> Entry | None:
    """The given compile of this repository, or its latest when `compile_id` is None."""
    if compile_id is not None:
        return entry(repo, compile_id)
    latest = recent(repo, limit=1)
    return latest[0] if latest else None


def new_run(repo: Path) -> int:
    """Reserve a run id. The row holds no state until the first checkpoint."""
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO runs (at, repo, status, state) VALUES (?, ?, 'running', '{}')",
            (time.time(), str(repo)),
        )
        return cur.lastrowid or 0


def forget_run(run_id: int) -> None:
    """Give back a reserved id whose run could not start."""
    with connect() as conn:
        conn.execute("DELETE FROM runs WHERE id = ? AND state = '{}'", (run_id,))


def save_run(run_id: int, status: str, state_json: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE runs SET status = ?, state = ? WHERE id = ?", (status, state_json, run_id)
        )


def load_run(repo: Path, run_id: int) -> str | None:
    """A run's last checkpoint as JSON. Ids from another repository read as None."""
    with connect() as conn:
        r = conn.execute(
            "SELECT state FROM runs WHERE repo = ? AND id = ?", (str(repo), run_id)
        ).fetchone()
    return r[0] if r else None


def runs(repo: Path, limit: int = 10) -> list[str]:
    """Checkpoints of a repository's runs as JSON, newest first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT state FROM runs WHERE repo = ? AND state != '{}' ORDER BY at DESC LIMIT ?",
            (str(repo), limit),
        ).fetchall()
    return [r[0] for r in rows]


def open_runs(limit: int = 100) -> list[str]:
    """Checkpoints of the runs in listed projects that nobody took or dropped, newest first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT state FROM runs WHERE state != '{}' AND json_extract(state, '$.closed') IS NULL"
            " AND repo IN (SELECT root FROM projects) ORDER BY at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [r[0] for r in rows]


def search_runs(query: str, repo: Path | None, limit: int) -> list[str]:
    """Checkpoints of runs, newest first, where every word of `query` appears in the request,
    the spec's intent, the id, the status, the agent, or a model. Without `repo`, every listed
    project is searched. Matching is in Python: SQLite folds case for ASCII only."""
    words = query.casefold().split()
    found: list[str] = []
    with connect() as conn:
        rows = conn.execute(
            "SELECT r.state, '#' || r.id, replace(r.status, '_', ' '), c.raw, json_extract(c.spec, '$.intent'),"
            " json_extract(r.state, '$.closed'), json_extract(r.state, '$.agent'),"
            " json_extract(r.state, '$.model'), json_extract(r.state, '$.models')"
            " FROM runs r LEFT JOIN compiles c ON c.id = json_extract(r.state, '$.compile_id')"
            " WHERE r.state != '{}' AND"
            + (" r.repo = ?" if repo else " r.repo IN (SELECT root FROM projects)")
            + " ORDER BY r.at DESC",
            (str(repo),) if repo else (),
        )
        for state, *texts in rows:
            text = " ".join(str(t) for t in texts if t is not None).casefold()
            if all(w in text for w in words):
                found.append(state)
                if len(found) == limit:
                    break
    return found


@dataclass(frozen=True)
class RunFacts:
    """How a run ended, without loading its evidence."""

    status: str
    closed: str | None
    rounds: int
    level: str | None


def run_facts(ids: set[int]) -> dict[int, RunFacts]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, status, json_extract(state, '$.closed'), json_extract(state, '$.rounds'),"
            " COALESCE(json_extract(state, '$.bundle.level'), json_extract(state, '$.limits.level'))"
            " FROM runs WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(ids)),),
        ).fetchall()
    return {r[0]: RunFacts(r[1], r[2], r[3] or 0, r[4]) for r in rows}


@dataclass(frozen=True)
class RunDetail:
    """What `insights` needs of a run, without its evidence."""

    id: int
    repo: str
    mode: str
    agent: str
    status: str
    closed: str | None
    note: str | None
    actions: list[dict[str, Any]]


def run_details(ids: set[int]) -> list[RunDetail]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, repo, COALESCE(json_extract(state, '$.mode'), 'implement'),"
            " json_extract(state, '$.agent'), status, json_extract(state, '$.closed'),"
            " json_extract(state, '$.note'), json_extract(state, '$.actions')"
            " FROM runs WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
            (json.dumps(sorted(ids)),),
        ).fetchall()
    return [RunDetail(*r[:7], actions=json.loads(r[7] or "[]")) for r in rows]


def run_tokens(mode: str, provider: str, repo: Path, limit: int = 30) -> list[int]:
    """Tokens of the latest finished runs in this repository with this mode and provider. A run
    that failed says how far it got, not what the work takes."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT json_extract(state, '$.tokens') FROM runs WHERE repo = ?"
            " AND json_extract(state, '$.mode') = ? AND json_extract(state, '$.agent') = ?"
            " AND status NOT IN ('running', 'failed') ORDER BY id DESC LIMIT ?",
            (str(repo), mode, provider, limit),
        ).fetchall()
    return [r[0] for r in rows if r[0]]


def intents(compile_ids: set[int]) -> dict[int, str]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, json_extract(spec, '$.intent') FROM compiles"
            " WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(compile_ids)),),
        ).fetchall()
    return dict(rows)


def add_project(root: Path) -> None:
    """Remember a repository for front ends that list projects. Adding it twice changes nothing."""
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO projects (root, at) VALUES (?, ?)", (str(root), time.time())
        )


def projects() -> list[str]:
    with connect() as conn:
        return [r[0] for r in conn.execute("SELECT root FROM projects ORDER BY at")]


def remove_project(root: Path) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM projects WHERE root = ?", (str(root),))
