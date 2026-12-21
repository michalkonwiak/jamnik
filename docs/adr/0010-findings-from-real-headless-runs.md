# 0010. What the first real headless runs changed

Status: accepted, 2026-12-21

## Context

The maintainer approved 6 model calls to check two mechanisms on real agent CLIs: resuming the same session after a failed first attempt, and the independent review of a high-risk task (`evals/results/headless-real-resume-review-20261221.json`). Three runs, sequential, each capped so it could not exceed its share:

1. Codex `gpt-6.2-sol`, `--max-rounds 1`: the request contradicted an existing test ("a discount above 100% is capped") and said "change only `src/shop/cart.py`, don't run the tests". The first attempt was refuted. The fix turn resumed the same Codex session: the session log holds both turns, and the reply cites the scope that only the first prompt contained. The agent refused to edit the test outside the scope, and the run ended `refuted`, which is the correct outcome.
2. Claude Code `sonnet`, same task: refuted, resumed in the same session (one session log, two turns), then `verified`. To get there it rewrote the existing test, outside the scope the user stated. JAMNIK reported a clean success.
3. Codex, high-risk migration with review, `--max-rounds 0`: the spec told the agent to "write a plan with a rollback path and stop for approval". In a headless run nobody approves, so the agent wrote the plan and stopped. The reviewer then ran on an empty diff, and the report replaced the agent's plan with "review findings left unfixed".

## Decision

- **Unattended workflow.** A headless run renders the spec with `policy.workflow(kind, risk, unattended=True)`. High risk asks for the plan and rollback path at the top of the report and then the work, and it no longer asks the agent to get its own review: JAMNIK reviews the diff. Interactive compiles keep the stop for approval.
- **No review of an empty diff.** The review runs only when the run changed files. It uses the agent's model, not the CLI's default (changed just before run 3).
- **The agent's reply is its own field.** `RunState.message` holds the agent's last reply; `note` holds what JAMNIK has to say (no change, commit failed, review findings left). The report prints both.
- **A stated scope is verified.** When the request limits the change to named paths that exist in the repository, the spec gets a `Scope` criterion (`ir.StayIn`). `verify` refutes it when the diff touches anything else. Checked on run 2's real worktree with no model call: `jamnik verify` after a fresh compile of the same request refutes `Scope`, naming `tests/test_discount_limits.py`.

## Consequences

- All four rules are deterministic and tested on fakes (`tests/test_loop.py`, `tests/test_verify.py`, `tests/test_policy.py`). Whether the unattended wording gets a real agent to carry out a high-risk task has not been run again: that needs another approved call.
- Scope detection is lexical. It reads "only X", "don't touch X", and "don't touch the tests" (existing test files frozen, new tests allowed). Scopes named only by module or function are not recognized.
- Resumed turns are not cheap: on Codex the fix turn cost 66.6k tokens against 49.3k for the first turn, and on Claude Code 117.7k against 112.1k, because the session's context is sent again. A refuted check costs about one more full turn, which is why the loop sends only the failing output and caps rounds, and why, outside bugfixes, a check that was already red before the run gets no fix turn at all.
