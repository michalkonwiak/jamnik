# 8. The headless loop: one session, proof from the orchestrator, review only when risky

Status: accepted, 2026-12-21.

## Context

ADR 0007 moved verification from the agent to `jamnik verify`. M3 needs the rest of the loop: run the agent unattended, check its work, and send failures back, without the token overhead ADR 0007 removed. Every extra agent turn resends the agent's whole context. A reviewer with a fresh context costs one more model call.

## Decision

- An agent CLI runs headless in a git worktree on its own branch (`agents.py`, `loop.py`). The user's working tree is never touched, and nothing is merged automatically.
- `verify` decides. The agent's report never sets the run's status.
- A refuted check resumes the same agent session (`codex exec resume`, `claude --resume`) with only the failing checks and their output tails. The agent already holds the spec and its own reasoning, so the fix turn is short.
- A fresh-context review runs once, and only for high-risk specs. It is a tool-free structured call through `backends.py`, with the spec and the diff. Medium and low risk rely on the checks.
- Rounds, tokens, and cost are capped before each turn starts.
- The Definition of Done checks run once before the agent starts. A check that already fails at HEAD is named as such in the fix prompt and the report, so the agent is not pushed into unrelated repairs and the user sees what was broken before. The check costs run time, not tokens.
- Each phase returns a new `RunState` that is saved to SQLite before the next phase starts, so a crashed run resumes from its last finished phase.
- Phase spans go to a local JSON-lines file in OpenTelemetry's span shape. No exporter dependency and no network.

## Consequences

- The best case costs one agent turn and zero extra model calls: the agent edits, the checks pass, and the result is committed.
- Every behavior above is tested with fake `codex` and `claude` executables (`tests/test_loop.py`). The real CLIs' resume and permission flags were taken from their installed `--help` output (codex-cli 0.177.4), and the first-turn flags have since run in one real session per CLI on 2026-12-21 (Codex `gpt-6.2-sol`, Claude Code `sonnet`): both passed the checks and the benchmark's hidden test on the first turn (`evals/results/headless-real-20261221.json`). Fix turns resumed the same session on both CLIs and the review call ran on Codex in a second approved check (`evals/results/headless-real-resume-review-20261221.json`, [ADR 0010](0010-findings-from-real-headless-runs.md)). The first real run found a crash when git had no identity; the finish phase now leaves the work staged.
- The worktree starts from HEAD without ignored files, so a check that needs installed dependencies (`node_modules`, a virtualenv) must be able to create them, or its verdict will be refuted or inconclusive for environmental reasons.
- A different reviewer model, as the roadmap first planned, is possible through `backends.py` but not the default. The same CLI is the one the user is known to have.
