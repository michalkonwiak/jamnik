# Roadmap

Each milestone ships a working command, tests that fail without it, a measured result where one applies, and updated docs. A milestone starts only when the one before it is verified. The order puts measurement before features, because a feature whose value is not measured cannot be kept or removed on evidence.

## M0. Prompt compiler (done)

- `TaskSpec` IR with origins, grounding checks, and diagnostics J000 to J008.
- Repository scan: commands with sources, agent docs, git state, symbol outlines, BM25 ranking, and an incremental outline cache.
- Policy tables for kind, risk, workflow, and Definition of Done, in Polish and English.
- `claude` and `codex` backends with strict schemas and tools disabled.
- `jamnik compile`, `run`, `log`, `install`, and the Claude Code hook.
- Compiler eval with 12 labeled cases and committed results.

## M1. Outcome benchmark

The question is whether a JAMNIK spec makes an agent ship correct code more often, and at what cost, than the raw prompt. An established skill set (pstack), alone and combined with JAMNIK, runs as a reference condition.

- 15 or more tasks across 3 fixture repositories (Python, TypeScript, and one with a database), each with hidden acceptance tests and an existing suite for regression checks.
- `evals/bench.py` runs each arm with `codex exec` in a fresh, temporary Git repository. The grader copies in hidden tests after the agent finishes and runs the fixture's original tests for regressions.
- Arms: raw, JAMNIK, pstack, and JAMNIK plus pstack. At least 3 runs per arm per task.
- Metrics: hidden-test pass rate, regression-suite pass rate, success without scripted clarification, tokens, and wall time. The current executor uses an empty diff as a clarification proxy. Paired comparisons use bootstrap intervals. Dollar cost depends on whether the backend reports it.
- An adversarial compiler set that tries to make the model invent requirements, so the grounding checks are measured, not only tested.

Exit: a committed report with all planned repeats. The [partial report](OUTCOME-BENCHMARK.md) records where the provider quota interrupted the run. If JAMNIK does not beat raw prompts on pass rate or cost, M2 starts with compiler improvements.

Status (2026-12-21): the harness, 25 validated tasks in 5 fixture repositories (4 Python, 1 TypeScript, 1 with SQLite), and the adversarial set are done. The full run is deferred to a benchmark stage the maintainer approves, with its call budget ([resource policy](RESOURCE-POLICY.md)). The partial Sonnet and Codex runs show every arm tied on pass rate. On Codex, JAMNIK cost more tokens and time than raw because of the compile call. M2 therefore starts by cutting compile cost.

## M2. Verification and evidence

- Compile cost first (done offline, model check pending): `evals/prompt_size.py` measures the compile prompt without a model. The Codex compile call no longer loads the user's plugins and MCP servers, and the repository map summarizes large trees by directory (−12% total prompt on this repository).
- Offline compile is the default (done, [ADR 0007](adr/0007-token-efficiency-offline-first.md)). Its file selection is scored for free by `evals/context_eval.py` against the benchmark's reference solutions: recall 0.567 before the Polish glossary and identifier matching, 0.88 after.
- `jamnik verify` (done): reads the last `TaskSpec` for the repository, runs its known commands and the Definition of Done checks, and records an evidence bundle: commands, exit codes, output tails, HEAD, diff hash, and time.
- Each acceptance criterion gets a verdict of `confirmed`, `refuted`, or `inconclusive` (done). Agent claims count as `inconclusive`.
- MCP server exposing `compile` and `verify`, so Cursor and other MCP clients get the same contract (done: `jamnik mcp`, stdio; client registration untested).

## M3. Execute and review loop

- `jamnik run --headless`: execute in a worktree, verify, then send the diff and evidence to a reviewer with a fresh context and a different model, and loop on refuted criteria within a cost cap.
- Checkpoints in SQLite so a run resumes after a crash. Every step is idempotent.
- OpenTelemetry spans for each phase, exported locally.

Status (2026-12-21): built and tested with fake agent CLIs ([ADR 0008](adr/0008-headless-loop-orchestrator-owns-proof.md)). `jamnik run --headless` runs the agent in a worktree, verifies, resumes the same session on refuted checks, reviews only high-risk specs, caps rounds, tokens, and cost, checkpoints every phase (`--resume`), and writes OpenTelemetry-shaped spans to a local file. Real sessions: one real session per CLI on 2026-12-21 (Codex `gpt-6.2-sol`, Claude Code `sonnet`): both passed the checks and the benchmark's hidden test on the first turn (`evals/results/headless-real-20261221.json`). Fix turns resumed the same session on both CLIs and the review call ran on Codex in a second approved check (`evals/results/headless-real-resume-review-20261221.json`, [ADR 0010](adr/0010-findings-from-real-headless-runs.md)). The reviewer uses the same CLI as the agent by default, not a different model.

## M4. Repository intelligence

- Tree-sitter symbols for the top languages, an import graph, and a mapping between tests and the code they exercise.
- Status (2026-12-21): a test-to-code map without tree-sitter is done. `Repo.imports` resolves Python and relative JS/TS imports, `Repo.tests_for` finds tests by name and by import (through re-export files), the offline spec lists the test of each top source file, and `verify` decides test criteria from git and the test command. Tree-sitter waits for an eval that shows the regex outlines failing.
- Facts carry content hashes. A fact whose source changed is marked stale and not shown.
- A larger fixture (more than 10,000 files) to find where lexical ranking fails, and graph ranking only if it measurably helps.

## M5. Memory and learning

- Answers to compiler questions become candidate repository facts. A fact is promoted only after the user confirms it or it recurs, and only if the compiler eval does not regress.
- Personal preferences live apart from project facts. Queries never join across repository roots.
- Every automatic change to policy or prompts is a versioned diff, gated on the evals, and revertible with one command. Nothing automatic may loosen a safety rule.

Status (2026-12-21): memory is done ([ADR 0009](adr/0009-memory-candidates-audit-revert.md)). Answers become candidates; confirmation or a recurring answer promotes them; confirmed facts that match a request reach the compiler as `M` facts; every change is an event that `jamnik memory revert` undoes; facts pinned to a file go stale when it changes. Promotion of a fact is not eval-gated: the evals cannot see a user's facts. The eval gate applies to automatic changes to policy or prompts, and JAMNIK makes none yet.


## M6. Desktop workspace, first vertical slice

The shortest path through the whole product in one window: onboarding, repository, request, compiled spec, headless run, verification, take or drop. Architecture in [ADR 0011](adr/0011-desktop-shell-over-a-local-core-protocol.md).

1. Core protocol: `jamnik serve` (JSON-RPC over stdio), typed and versioned, with generated TypeScript types. Runs execute in child processes; progress arrives as `run.event` notifications; cancel keeps the checkpoint.
2. Tauri shell: finds and supervises Core, forwards allow-listed calls, native folder picker.
3. UI: onboarding from `doctor`, projects, a composer that compiles offline on request (each compile is recorded, so it does not run on every keystroke), the run view driven by real events, verification and take or drop.
4. Design system: tokens, type, color in light and dark, the components the slice uses, keyboard-first navigation.
5. Verified in the running app at several window sizes, with long specs and a long run history.

Exit: a new user goes from opening the app to a verified, taken change without the terminal, and every control on screen is wired to Core or marked unavailable.

## M7. Workspace depth

- Live agent output inside a turn, from the agent CLIs' event streams.
- Diff review in the app (Monaco), the spec editor (requirements, constraints, criteria), memory management, the command palette.
- Packaging: a signed, notarized macOS build that bundles Core; release automation; update channel.
- Measured budgets for startup time, memory, and UI frame time, checked in CI.

## Later

- Parallel attempts (competing implementations in separate worktrees) only for task kinds where M1 data shows a gain.
- Windows and Linux builds.
