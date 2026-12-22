# Architecture

JAMNIK is one Python package, `src/jamnik`, with no server and no background process. A compile reads the repository, makes at most one model call, checks the result, and renders a prompt.

## Data flow

```
request ──► repo.scan ──► Repo (files, commands, agent docs, doc sections, git, outlines)
               │
               ▼
        compiler.compile_task
               │  offline: policy.classify + locate.find
               │  model:   build_prompt ─► Backend.complete ─► Draft
               ▼
        compiler.ground   (quotes, fact ids, paths, numbers, coverage)
               │
               ▼
        TaskSpec + Diagnostics ──► render (claude | codex | markdown)
               │
               └──► store.record (SQLite, keyed by repository root)
```

A headless run (`jamnik run --headless`, `loop.py`) continues from the recorded spec:

```
TaskSpec ──► loop.start (git worktree on branch jamnik/run-N, checkpoint)
               │
               ▼
        execute: Agent.start ──► verify ──refuted──► fix: Agent.resume (same session) ─┐
               ▲                   │ passed, high risk ──► review: Backend.complete ──┤
               │                   │ passed ──► finish: commit to the run's branch    │
               └───────────────────┴──────────────────────────────────────────────────┘
        a refuted check runs once more at the base commit (lazy baseline, ADR 0024)
        every phase: store.save_run checkpoint, trace span; caps on rounds, tokens, cost
```

That is the path of a change. `intent.route` settles before the compile what the request wants back, and an answer takes a shorter one ([ADR 0029](adr/0029-intent-decides-the-workflow.md)):

```
question, investigation, plan, review ──► Agent.start (read-only, in the checkout) ──► answered ──► reply: Agent.resume
that answer, carried out ──► loop.start(basis) ──► Agent.fork (same conversation, own worktree) ──► verify ...
"run the tests" ──► verify (in the checkout, no agent)
```

## Modules

Each module owns one body of knowledge. Nothing imports a private name from another module.

`ir.py` defines `TaskSpec` and its parts. It is the contract between every other module. The types carry the invariants: a `Requirement` has an `Origin` (`Stated`, `FromRepo`, or `Answered`), and there is no inferred origin. Questions are blocking by construction.

`repo.py` knows the repository. `scan` lists files through `git ls-files` (or a directory walk outside git), skips secret-looking paths, keeps at most 6,000 files (code and docs first, every directory represented), reads agent docs, and detects test, lint, typecheck, format, and build commands from `Makefile`, `justfile`, `package.json`, `pyproject.toml`, `Cargo.toml`, and `go.mod`. A Makefile target wins over an inferred command. `Repo.search` ranks files with BM25 over identifier-split tokens of the path and its symbol outline. The query is widened by `repo.GLOSSARY`, a table of Polish word stems and the English identifier words they usually mean ("rabat" adds `discount`), with common verb prefixes stripped first. `Repo.tests_for` maps a source file to its tests: test files named after it (`test_cart.py`, `cart.test.ts`) and test files that import it, directly or through an `index.ts` or `__init__.py` that re-exports it (`Repo.imports` resolves Python and relative JS/TS imports). The offline compile lists the test file of each of its top three source files. A file whose text contains an exact identifier from the request (`nights_count`, `changePlan`) ranks above every file that does not, because outlines do not show names used inside function bodies. `Repo.doc_sections` splits the project's prose docs (Markdown at headings; other formats whole) and `Repo.doc_search` ranks those sections for a request. It widens the query with the symbols of the best-matching code files, so a Polish request that names `order_total_cents` still finds an English section about shipping. `Repo.facts` numbers every claim with its source.

`locate.py` finds where in the code a request is probably about: functions, methods, and class headers with their line ranges, ranked by their bodies (ADR 0033). The offline compile uses it. `Repo.search` still ranks whole files for the model compile's repository map and for doc search.

`intent.py` reads from the request which mode it gets: rules over sentences in English and Polish, no model. `ir.Mode` names the modes, `loop.py` gives each its workflow and budget.

`policy.py` is the engineering policy as tables: keyword patterns for task kind in Polish and English, risk signals, a workflow per kind, extra steps per risk level, and the Definition of Done. Changing policy means editing one table.

`compiler.py` turns a request into a `TaskSpec`. It owns the model instructions (`SYSTEM`), the `Draft` schema the model fills, the repository map, and `ground`, which checks every model claim:

- A requirement survives only if its quote occurs in the request or in an answer, and if its text adds no number the user did not give.
- A repository constraint survives only if its fact id exists. Business rules come from doc sections the compiler sent as `<domain_docs>` facts `D1`, `D2`, ...; a section reaches the spec's facts only when a requirement cites it.
- A file survives only if it exists in the repository.
- A command check is marked `known` only if the repository defines that command.
- Criteria cover only requirements that survived.

The model compile fills an 8,000-character budget with ranked doc sections. Unmatched sections can fill remaining space in document order, which helps when the request and docs use different languages. Sections longer than 1,500 characters and sections left over after filling the budget appear in the heading index, which lists up to 60 pointers. The model can ask the implementing agent to read an indexed section as an assumption. A heading alone supplies no citable fact.

`render.py` lays out a `TaskSpec` for a target agent within a token budget. The request comes first and the Definition of Done last. Context is trimmed first when the budget is tight.

`backends.py` runs `claude -p` or `codex exec` with a strict JSON schema, tools disabled, in a temporary directory. It sets `JAMNIK_INNER=1` so JAMNIK's own hook does not fire inside the call.

`verify.py` checks a stored `TaskSpec` against the working tree. It runs the Definition of Done commands (`policy.CHECK_ROLES`) and the criterion commands that `compiler.is_known_command` accepts, each once, through `shlex.split` without a shell. Verdicts come from exit codes and git only. It returns an evidence `Bundle`, which `cli.py` stores. Each finding records its basis (executed, static, observation, model), its limits, and an action. `behavior.py` interprets test runs as a behavior delta (added, changed, removed, untested), and `runners.py` holds what is specific to each test runner: narrowing to single files and reading failed tests. `report.py` turns a bundle and a review into the one change report the CLI and the desktop show (ADR 0023).

`config.py` resolves which provider, model, and effort each role uses: task, project, global, default (ADR 0025). `catalog.py` asks the installed CLIs what they offer: models, efforts, sign-in state, and plan limits. `usage.py` reports what model calls cost from the `calls` table that `loop.py` and `store.record` fill, and `insights.py` says what stands out in it (ADR 0036). `budget.py` proposes what a run may spend and says what each CLI can hold to (ADR 0034). `tree.py` decides which code a run works on and makes the copy (ADR 0032).

`vcs.py` works on the user's checkout: status, staging by file or hunk, commits, branches, and the remote (ADR 0026). It refuses to act on a state other than the one the caller names.

`forge.py` works on pull requests (ADR 0027). The `Forge` protocol is what a hosting service must offer, `GitHub` implements it through the user's `gh`, and `forge_for` picks one by the remote's URL. Readiness, matching taken runs to a branch, the proposed description, and the model review do not depend on the service.

`store.py` keeps compile history, evidence bundles, and the symbol-outline cache in one SQLite file (`~/.local/state/jamnik/jamnik.db`, or `$JAMNIK_HOME`). Every row is keyed by repository root.

`agents.py` runs coding agents headless. `CodexAgent` uses `codex exec --json` with a workspace-write sandbox and `codex exec resume` for later turns; `ClaudeAgent` uses `claude -p --output-format stream-json` with `acceptEdits` and lets Bash run only the repository's check commands. A read-only agent gets no edit tools (Claude Code) or a read-only sandbox (Codex). Each turn returns the last message, usage, the steps that made the context grow, and a session id. A turn gets a `Limit`: `backends.ClaudeStream` counts each model call once and stops the CLI at the first tool result past it (ADR 0030). `backends.py` stays the tool-free JSON seam for compiles and reviews.

`loop.py` is the headless run as a state machine over `Phase` (execute, verify, fix, review, finish). Each phase returns a new `RunState`, which `store.save_run` checkpoints, so `resume` continues from the last finished phase. A refuted check sends only the failing checks and their output tails back to the same agent session. A fresh-context review runs at the deep verification level, which high-risk specs get by default (ADR 0024). A check that fails is run once at the base commit to learn whether it failed before the run. Rounds, tokens, and cost are capped. The finish phase commits the changed files, minus secret-looking files and dependency directories, to the run's branch. The agent gets the unattended workflow (no stop for approval). A run whose only failures were red before it started spends no fix turn outside bugfixes. One process drives a run at a time (`loop.claimed`, a pid lock); `take` applies a finished run's diff to the user's tree and `drop` removes it. `trace.py` writes one OpenTelemetry-shaped span per phase to a local JSON-lines file.

`memory.py` keeps what JAMNIK learns from the user in two SQLite tables: `memory` rows (scoped to a repository root or to `user`) and append-only `memory_events` with each row before and after a change. Answers to compiler questions become candidates; a confirmation or a recurring identical answer promotes them. `memory.relevant` returns confirmed, fresh memories that share words with the request as facts `M1`, `M2`, ..., which `compile_task` adds to the repository facts. A memory pinned to a file stores the file's SHA-256 and is stale, and left out, once the file changes.

`mcp_server.py` exposes `compile`, `verify`, and `remember` over MCP (stdio) with the same records as the CLI; `compile` defaults to the offline backend. `hook.py` is the Claude Code `UserPromptSubmit` hook; it skips follow-up turns (`policy.is_followup`). `doctor.py` checks the environment JAMNIK relies on and names a fix for each problem. `runtime.py` is the Core protocol for the desktop app (`jamnik serve`, JSON-RPC over stdio): the same Core calls as the CLI, runs in child processes, and `run.event` notifications from their checkpoints. `cli.py` is the Typer shell. Neither holds logic that the other modules do not already own.

## Why these technologies

| Choice | Reason |
| --- | --- |
| Python 3.12+, uv | Fast installs, `uv tool install` gives a global `jamnik` command, and the stack the author knows best. |
| Pydantic | One model defines the IR, validates model output, and generates the JSON schema the model fills. |
| Typer and Rich | A typed CLI with little code. Rich writes to stderr so stdout stays pipeable. |
| SQLite (stdlib) | Local, zero-setup, and transactional. It stores history and the outline cache. |
| Agent CLIs as backends | No API keys, and the user's existing auth, model access, and billing apply. See ADR 0002. |
| Not adopted yet: MCP, OpenTelemetry, tree-sitter | Each lands with the milestone that needs it (see ROADMAP). Adding them now would be code without a user. |

## Failure behavior

- A backend failure exits with code 2 and a message. No partial spec is printed.
- The hook catches every exception, writes a note to stderr, and lets the prompt through unchanged.
- Model output that does not match the schema fails Pydantic validation at the boundary. Inside the system, types are trusted.
