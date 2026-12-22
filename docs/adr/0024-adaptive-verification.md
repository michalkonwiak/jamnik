# 0024. Adaptive verification: a lazy baseline and levels of evidence

Status: accepted, 2026-12-22. Amends ADR 0021 (adaptive execution, deferred there).

## Context

The owner set the bar: two minutes of verification is not an acceptable default, and incomplete verification must never be shown as full confirmation.

The profile on JAMNIK's own repository: `verify` on a clean checkout of HEAD under the sandbox took 97.1 s. pytest took 95.0 s, pyright 1.9 s, and ruff 0.1 s. The measurement used a script that calls `verify` on a temporary worktree; other test runs overlapped part of it, so 97 s is an upper value. The test suite is almost all of the cost. A headless run ran `verify` twice before this decision: once as the baseline before the agent started, to learn which checks already failed, and once after its turn. The baseline served one purpose, telling an old failure from the agent's, and every run paid for it, including the common run where every check passes and the answer is never used.

## Decision

1. **Lazy baseline.** A run starts with the agent's turn. When `verify` refutes a Definition of Done check, that check's command runs once at the run's base commit, in a temporary worktree (`verify.failing_at`), and the run records whether it failed there too (`RunState.preexisting`, with `baselined` listing what was checked). A run whose checks pass never checks the base. Runs checkpointed in the old baseline phase resume at the agent's turn.
2. **Levels as evidence policies** (`verify.VerifyLevel`). A level says how much evidence verification gathers and so what the report may claim:
   - `fast`: the tests that depend on the change (the import-graph selection of ADR 0018), lint, types, the project rules, and old tests on new code. The change's tests do not run on the code before it. When the selection is bounded and passes, a `Level-fast` finding stays inconclusive ("the full test suite ran"). The report then cannot say `take` and a run cannot end `verified`. When the selection is unbounded, the full suite runs and the level costs nothing in evidence.
   - `standard`: the full suite and the behavior delta. The default.
   - `deep`: standard plus the model review, whatever the risk (headless runs).

   The user chooses with `jamnik verify --fast`, `jamnik run --level`, or the `level` parameter of `runs.start`. By default a run gets `deep` for high-risk specs, which is the earlier behavior (the review ran only for them), and `standard` otherwise. JAMNIK never picks `fast` for the user, because it gathers less evidence. The report names the level and lists what did not run (`Report.not_run`, for example the model review on a standard run).

Deferred, with reasons:

- **Running the checks in parallel.** On the measured repository lint and types take 2 s next to a 95 s suite, so the saving is small. Parallel runs also need cancellation to kill every process group on Ctrl-C, not only the one in the main thread. Revisit when a repository with a slow type checker shows up.
- **Caching check results.** A result keyed by the tree's content and the command is still stale when the toolchain or a package cache outside the tree changes, and a stale pass is a false confirmation. Not worth it before measurements show repeated verification of identical trees.

## Consequences

- A passing headless run on JAMNIK no longer pays about 97 s for the baseline. A failing check costs one extra run of that command at the base, as before, but only for the checks that failed.
- The desktop timeline no longer shows a baseline step.
- `fast` is for iterating. It reports exactly what it ran, and its missing evidence is an item in the report, not a footnote.
