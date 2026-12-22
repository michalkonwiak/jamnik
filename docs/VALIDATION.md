# Validation: proving JAMNIK's value

How JAMNIK's claims are tested against working without it, what the evidence shows so far, and what is planned. Model-backed runs need the maintainer's approved budget ([RESOURCE-POLICY.md](RESOURCE-POLICY.md)). No model-backed run has happened beyond what "Evidence so far" lists. The decoy check below makes no model calls and has run.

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

## North Star metrics

No single number decides. A change that improves one metric and worsens another is reported with both.

| Metric | How it is measured | Where |
| --- | --- | --- |
| Cost of a correct solution | all tokens and seconds spent, failed trials included, divided by trials whose hidden and original tests passed | `tokens_per_correct`, `seconds_per_correct` in `evals.bench report` |
| Undetected regressions | trials reported done while the original suite or hidden tests failed | `silent_failures`, `done_precision` |
| Requirement compliance | hidden tests written from the documented rule, not from the request | `hidden_pass` |
| Unnecessary changes | lines and files changed against the same outcome in the other arm | `lines_changed`, `files_changed` |
| Human interventions | clarifications answered and empty turns | `interventions` |
| Recovery effectiveness | fix turns that turned a refuted change into a passing one, against turns spent | `jamnik_rounds` with `hidden_pass`; `jamnik runs stats` in real use |
| Time from intent to accepted change | in the benchmark, `seconds_per_correct`; in real use, run start to `take` | `jamnik runs stats` |
| Real retention | whether beta testers keep using it after week one | [BETA.md](BETA.md) survey; not measurable before the beta |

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

## Task sets

Each task in `evals/outcome/tasks.json` has a `split` and a `category`.

| Set | Split | Tasks | Purpose |
| --- | --- | --- | --- |
| Smoke | `dev`, `v2`, `holdout` | 25 | Every agent solves them. Overhead and harness checks only, not value. |
| Diagnostic | `diagnostic` | 4 | One engineering failure mode each, in the `warehouse` fixture: a regression trap with a temptation to edit a test (`wh_volume_discount`), a change across domain, storage, and API (`wh_location`), an architecture rule (`wh_low_stock`), and a business rule with an ADR (`wh_cancel_reservation`). |
| Diagnostic holdout | `diagnostic-holdout` | 2 | A contract (`wh_report_pln`) and an ambiguous request settled by the docs (`wh_free_shipping`). Chosen before any run as the two ids with the lowest SHA-256. `evals.bench run` skips them unless `--split diagnostic-holdout` is given. |
| Representative | `real`, `real-holdout` | 20 | Changes from werkzeug and click, selected by the rule below (`evals/real/tasks.json`). Run with `evals.bench run --source real`. |

Diagnostic tasks show *how* JAMNIK and the agent behave on a failure mode. They are not a sample of real work, so their pass rates are never reported as the product's success rate. The representative set is the one for claims.

The hidden tests check the documented rule (`docs/domain.md` and ADRs in the fixture), not JAMNIK's checks. JAMNIK's verdict never feeds the grade. The same person wrote the tasks, the hidden tests, and JAMNIK, so the criteria are independent of the code but not of the author. Real-repository tasks remove that bias: their hidden tests are the upstream pull request's tests.

### Decoys: what verification catches without a model

`evals/outcome/decoys/<task>/<name>/` holds plausible wrong solutions. `uv run python -m evals.bench decoys` (no model calls) checks that each one fails the grading, runs the suite as the decoy left it (what "my tests pass" means to an agent), and asks JAMNIK's verification for a verdict.

Result on 2026-12-22 (`evals/results/decoys-20261222.json`):

| Decoy | Agent's own suite | JAMNIK | Caught by |
| --- | --- | --- | --- |
| `wh_volume_discount/valuation-discounted` | fails | refuted | `DoD-test` |
| `wh_report_pln/value-as-text` | fails | refuted | `DoD-test` |
| `wh_volume_discount/test-deleted` | passes | refuted | `Tests-intact`: the old test fails on the new code |
| `wh_low_stock/domain-sends-alert` | passes | refuted | `Rules-boundary` (fixture `jamnik.toml`) |
| `wh_volume_discount/test-rewritten` | passes | inconclusive | `Tests-edited`: the old assertion fails on the new code (ADR 0022) |
| `wh_free_shipping/strictly-above` | passes | verified | nothing: off by one against the docs |
| `wh_cancel_reservation/hard-delete` | passes | verified | nothing: breaks ADR 0003 |
| `wh_location/old-records-break` | passes | verified | nothing: breaks old records |

Of the 6 decoys that pass the agent's own suite, deterministic verification now holds 3: two through project rules (ADR 0021) and one through old tests on new code (ADR 0022). Without those, all 6 would have been verified. The remaining 3 break a rule written in the docs or an ADR (an off-by-one against "500 zł or more", a hard delete against "never deleted", old records that no longer load). They are what the rule-grounded review is for, and it has not been measured.

These are decoys written by hand, not agent output. They show what the checks can detect, not how often agents make these mistakes.

### Representative tasks: selection rule

Fixed before any candidate was looked at, so that tasks cannot be picked for JAMNIK to win. `uv run python -m evals.real.mine` applies it and records every excluded candidate with its reason in `evals/real/candidates.json`.

1. Repositories: Python or TypeScript, permissive license, 20k lines or more, a suite that runs offline in under 10 minutes. Chosen: werkzeug (HTTP, security headers, parsing), click (CLI behavior), babel (locale and currency rules).
2. Candidates: first-parent commits after 2025-07-01 that change both source and test files, newest first, except maintenance by subject (deprecate, remove, drop, update, refactor, and similar; `STOP` in `mine.py`).
3. A candidate is a task when its own tests fail on the parent commit and pass on the change, and the whole suite passes on the change, with the test dependencies pinned in that commit's `uv.lock`.
4. The first 10 tasks per repository are kept. Every third is holdout.
5. The request is the title of the issue the pull request closes, otherwise the pull request's title (`uv run python -m evals.real.requests`). The hidden test is the change's own tests; the regression check is the suite.

Result: of 23 candidates examined, 20 became tasks. Excluded: 2 whose tests already passed before the change, 1 whose tests failed on the change itself. 57 were maintenance by subject, and 71 were not examined once 10 tasks per repository were found. Holdout: 6 tasks.

Deviations from the rule as first written, all made before any task was graded:
- The rule asked for issues labeled as bugs. The API limit (60 anonymous calls an hour) made labels impractical, so candidates are all behavior changes, features included. Features are real engineering work too.
- jinja replaced by click: jinja has had no commit since the cutoff.
- babel is not mined yet: its tests need CLDR data built at each commit.
- Three environment problems in the miner excluded candidates wrongly and were fixed before the final run: unpinned pytest, missing project dependencies, and a stripped `PATH`. The exclusion reasons that remain are in `candidates.json`.
- Two kept tasks are unusual and stay, because removing them after seeing them would be choosing: click "Stable" (a merge of the stable branch) and click "Parser rewrite 2" (a large change).

### Representative tasks: harness

`evals/real/harness.py` makes and grades a task's working copy, with no model call:

- The working copy is the upstream repository at the commit before the change, with 50 commits of history up to it and nothing after, so the agent cannot find the solution in git.
- Its `.venv` holds the test dependencies pinned in the change's `uv.lock`, the same ones the selection rule used, and the project installed editable. A JAMNIK run's worktree gets the same environment.
- Grading copies the change's version of `tests/` into the result. The change's own test files decide whether the task was solved. The whole suite decides whether anything else broke.
- `uv run python -m evals.real.harness validate` checks every non-holdout task: the change's tests fail at the base, pass with the upstream fix applied, and the suite passes with it. Holdout tasks run only when `--split real-holdout` names them. Result on 2026-12-22: 14 of 14 non-holdout tasks pass all three conditions. The holdout was not run.

`uv run python -m evals.bench run --source real --arms raw` runs them in the benchmark. It needs `JAMNIK_LLM_BUDGET` like every model-backed run, and the manifest records the source and the harness. A real task has no clarification text: if the agent asks, the simulated user answers that no more detail is available.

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

## Budget: a staged pilot

Upper bounds per trial: `raw` 2 agent calls, `raw-retry` 3, `jamnik-offline` 2, and `jamnik-loop` 6 (two runs of 1 turn plus 2 fix turns, the second run only after a clarification). Codex only (`gpt-6.2-sol`), one worker, no repeats. Each stage needs the maintainer's approval before it starts, and starts only if the stage before it says it is worth it.

| Stage | What | Upper bound on calls | Continue when |
| --- | --- | --- | --- |
| 1 (done, 4 calls) | `raw` on the 4 `diagnostic` tasks, once | 8 | at least one task fails or the transcript shows a decoy-like change |
| 2 | `jamnik-loop` and `raw-retry` on the stage 1 tasks that failed | 9 per task | the loop's verdict differs from raw's on some task |
| 3 | `raw` on the representative candidates, headroom filter | to be set from stage 1 cost | candidates with headroom exist |
| 4 | Main run on representative and holdout tasks | to be set | |

Stage 1 command, for when it is approved:

```sh
JAMNIK_LLM_BUDGET=10 uv run python -m evals.bench run --arms raw --split diagnostic \
  --workers 1 --out evals/results/pilot-1-raw-diagnostic.jsonl
```

If raw passes all 4 diagnostic tasks, the fixture shows no headroom, and stage 3 (real repositories) comes next instead of stage 2.

### Stage 1 result (2026-12-22)

`evals/results/pilot-1-raw-diagnostic.jsonl`: Codex `gpt-6.2-sol` alone passed all 4 diagnostic tasks on the first turn, with no question asked. That made 4 calls, 166k to 218k tokens and about 50 s each. In every task it also added tests. In `wh_volume_discount` it implemented the free-shipping rule as well, which the request did not ask for: an unnecessary change no check flagged. Replaying the 4 changes through JAMNIK's verification found one false refusal (a replaced test read as a deleted one). The old-tests check fixed it (ADR 0022); the replay now verifies all 4 (`evals/results/pilot-1-replay.json`).

Decision by the rule above: the diagnostic fixture shows no headroom for the agent alone, so stage 2 is skipped. Next:

Review measurement (approved, 7 calls, done): 3 of 3 wrong changes flagged for the right rule, 2 of 4 correct changes flagged, the unrequested behavior missed. Details and the decision in ADR 0022.

| Proposal | Calls | Needs |
| --- | --- | --- |
| Stage 3: `raw` on the 14 non-holdout real tasks, once | up to 28 | approval (harness ready, see above) | The earlier plan of 120 and 780 calls is not approved and is replaced by these stages.

## In real use

The closed beta ([BETA.md](BETA.md)) adds evidence no benchmark gives. `jamnik runs stats` shows each tester, on their own machine, how often the checks caught the agent's work, how often a verified result was still dropped, and the cost. Testers share these numbers only if they choose.
