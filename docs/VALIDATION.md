# Validation: proving JAMNIK's value

How JAMNIK's claims are tested against working without it, what the evidence shows so far, and what is planned. Model-backed runs need the maintainer's approved budget ([RESOURCE-POLICY.md](RESOURCE-POLICY.md)). Nothing on this page has run beyond what "Evidence so far" lists.

## Claims under test

Each claim has a hypothesis that could fail. A negative result is reported with its cause and changes the product ([ADR 0020](adr/0020-verified-delegation.md)).

| Claim | Hypothesis | Primary metric |
| --- | --- | --- |
| You can trust JAMNIK's "done" | Fewer reports of done that the tests refute than with the agent alone | `silent_failures`, `done_precision` |
| JAMNIK does not make agents worse | First-pass correctness at least equal to raw | `first_pass`, `hidden_pass` |
| Regressions are caught before you see them | Fewer runs that break the existing suite | `regression_free` |
| Requirements are met, scope is kept | Fewer runs that miss a stated rule or edit outside the asked scope | hidden-test pass on rule tests; scope violations from the diff |
| The overhead is bounded | Tokens and time within a stated margin of raw | `tokens`, `seconds`, paired against raw |
| Less of your attention is needed | No more human interventions than raw | `interventions` (questions answered, empty turns) |
| Results repeat | The arm's outcome on a task is the same across repeats | per-task agreement across 3 repeats |
| Iterations pay for themselves | Fix turns convert refuted work into passing work | `jamnik_rounds` against `hidden_pass` |
| Changes stay small | Diff size no larger than raw for the same outcome | `lines_changed`, `files_changed` |

Definitions, in `evals/bench.py`:
- `reported_done`: what the user is told. For a prompt-only arm, the agent ended with a change and no error. For `jamnik-loop`, JAMNIK's verdict was `verified`.
- `silent_failures`: trials that reported done while the hidden tests or the original suite failed, divided by all trials. This is the case where a user would have shipped broken work.
- `done_precision`: of the trials that reported done, the share whose tests passed.

## Evidence so far

From 249 archived trials: Sonnet 68 and Codex 49 in `evals/results/`, and 132 pilot trials kept locally in `evals/outcome/runs/`. Computed with `uv run python -m evals.bench report <file>` on 2026-12-22.

| Finding | Numbers |
| --- | --- |
| No arm failed silently | `silent_failures` 0.0 and `done_precision` 1.0 in every arm and every file |
| Every arm passed when no question was asked | first pass 1.0 for raw, pstack, and JAMNIK on Sonnet and Codex |
| JAMNIK's questions cost first passes | pilots: JAMNIK 7/9, 6/12, and 10/12 against raw 9/9, 12/12, and 12/12 |
| Model compile is expensive | Codex: +63.6k tokens (27.7k to 102k) and +33.6 s (28.1 to 39.8) per task against raw |
| The loop arm has no data | `jamnik-loop` was added on 2026-12-22 and has run only against fake agents |

The fixture tasks are too easy to show any value. Every agent solves them, so whatever JAMNIK adds can only cost. Those 25 tasks remain a smoke test and a cost-overhead check. They do not test JAMNIK's claims.

## Arms

| Arm | What it isolates |
| --- | --- |
| `raw` | The agent alone with the user's words. It may run tests itself, as agents do by default. |
| `jamnik-offline` | The effect of the spec as a prompt, with no extra turns. |
| `jamnik-loop` | The whole product: offline spec, worktree, checks before and after, up to 2 fix turns on refuted checks, and JAMNIK's verdict. |
| `raw-retry` | Controls for extra turns: after the first turn, the agent gets one more turn that says "check your work: run the project's tests and checks, and fix anything that fails", with no evidence. If `jamnik-loop` beats `raw` but not `raw-retry`, the gain came from turns, not verification. |
| `jamnik`, `pstack`, `jamnik+pstack` | Secondary. Model compile and the reference skill set; run only when a question needs them. |

All arms use the same agent CLI, model, reasoning effort, timeouts, and simulated clarification answer.

## Tasks that can show a difference

A task belongs in the main set only if raw agents fail it sometimes. Three sources:

1. **Regression traps in the fixtures.** The obvious fix breaks an existing test or a documented rule elsewhere, as when changing rounding in one function breaks a total computed in another. Cheap to build; the checks the loop runs can catch them, while the raw agent must think to run the right suite.
2. **Real repositories at pinned commits.** Mid-size open-source Python and TypeScript projects (20k lines or more) under permissive licenses. Each task is a merged bug-fix pull request:
   - the repository at the parent commit;
   - the request written vaguely, the way an engineer types it, from the issue;
   - the hidden test: the pull request's own tests, which must fail before the fix and pass after;
   - the regression check: the project's suite.

   `evals.bench validate` already checks the fail-before, pass-after property. The fixtures reference the upstream repositories by URL and commit and are not copied.
3. **Rule-heavy tasks.** Business rules live in docs or ADRs, not in code, as in the existing rental fixture. They test whether facts and scope checks help.

Headroom filter: a pilot of raw on each candidate, 2 repeats. Keep tasks where raw passes 1 or 0 times out of 2. This pilot is the only budget-spending step before the main run.

## Protocol

1. Build the tasks and run `evals.bench validate` (no model calls). The `raw-retry` and `jamnik-loop` arms exist and are tested with a fake agent.
2. Commit the task list, arms, repeats, model, and analysis plan as a manifest before any trial runs. The harness refuses to append to a file whose manifest changed.
3. Hold out a third of the tasks. Analysis decisions use the development split only, and the holdout result is the headline.
4. Run 3 repeats per arm, one worker, in randomized order, within the approved budget (`JAMNIK_LLM_BUDGET`).
5. Report with `evals.bench report`: paired bootstrap 95% intervals per metric against `raw` and `raw-retry`, a per-task table, and coverage.
6. For every task where a JAMNIK arm lost, read the transcript and record the cause in [OUTCOME-BENCHMARK.md](OUTCOME-BENCHMARK.md): a compiler error, a missed check, a wrong verdict, or cost.

## Budget

Upper bounds per trial: `raw` 2 agent calls, `raw-retry` 3, `jamnik-offline` 2, and `jamnik-loop` 6 (two runs of 1 turn plus 2 fix turns, the second run only after a clarification).

| Step | Trials | Upper bound on calls |
| --- | --- | --- |
| Headroom pilot, 30 candidate tasks × raw × 2 | 60 | 120 |
| Main run, 20 tasks × 4 arms × 3 repeats | 240 | 780 |

Expected use is lower: most trials take one turn. The maintainer approves each step separately.

## In real use

The closed beta ([BETA.md](BETA.md)) adds evidence no benchmark gives. `jamnik runs stats` shows each tester, on their own machine, how often the checks caught the agent's work, how often a verified result was still dropped, and the cost. Testers share these numbers only if they choose.
