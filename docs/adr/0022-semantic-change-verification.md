# 0022. Semantic change verification: deterministic evidence first, a rule-grounded review only where it pays

Status: accepted, 2026-12-22. Amends ADR 0021 (Tests-intact).

## Context

Passing checks do not prove that a change does what the user meant. ADR 0021's decoys showed it: of 6 hand-written wrong solutions that pass the suite the agent left behind, project rules refused 2, and nothing caught the other 4.

The first real agent runs on the diagnostic tasks (pilot stage 1, Codex `gpt-6.2-sol`, 4 calls) added evidence from the other side:

- All 4 changes were correct by the hidden tests, and in every one the agent added tests.
- `Tests-intact` as built in ADR 0021 refuted one of the 4 correct changes. The agent had replaced `test_line_total_for_a_few_units` with a stronger parametrized test under a new name. A rule by name cannot tell a replacement from a deletion. One false refusal in four real runs would cost a fix turn and the user's trust.
- On `wh_volume_discount` the agent also implemented free shipping, which nobody asked for. No check noticed.

Inputs available to a verifier: the user's request, the spec's requirements and cited facts, the business rules in docs and ADRs, the repository's contracts (its tests and public functions), the diff, and the evidence of the checks.

## Decision

Verification climbs a ladder and stops at the first step that decides. Each step is used only when the steps below it cannot decide. A step that cannot decide never counts as a confirmation.

1. **Checks the repository defines** (suite, lint, types): unchanged.
2. **Deterministic change checks**: scope, project rules, and now **old tests on new code**. When the suite passes and the change removed, skipped, or edited tests that existed at HEAD, the HEAD version of the test file runs against the new code with the trusted test command.
   - It passes: the change hid nothing. No finding, whatever the names.
   - It fails, and tests were removed or skipped: `Tests-intact` refuted, with the evidence.
   - It fails, and tests were only edited: `Tests-edited` inconclusive. The change alters behavior an existing test pinned. That can be what the user asked for, so the user decides; no fix turn is spent.
   - It cannot run alone: removal or skipping refutes by name, as before.
3. **Rule-grounded review** (one model call, selective): the reviewer reads the spec, the full text of the doc sections the spec cites (from the trusted origin repository, never the worktree), and the diff. It must quote the rule a change breaks. It runs only where step 2 passed and the spec is high-risk, as the existing review did. Whether to extend it to medium-risk specs that cite business rules is decided by measurement, not here.

What is not done:

- No model call decides that a change is correct. The review can only raise findings; its approval adds nothing to the verdict.
- No generated tests from docs. They would need a model, could encode the wrong reading of a rule, and a passing generated test would look like evidence.

## Evidence

- Decoys (`uv run python -m evals.bench decoys`, `evals/results/decoys-20261222.json`): verification refuses or holds 3 of the 6 suite-passing decoys, up from 2. The edited-assertion decoy is now `Tests-edited`.
- Replay of the 4 real pilot changes (`uv run python -m evals.bench replay evals/results/pilot-1-raw-diagnostic.jsonl`, `evals/results/pilot-1-replay.json`): 0 correct changes refused, down from 1.
- The rule-grounded review has not been measured. `evals.bench review --dry-run` lists 7 changes it would review (3 decoys that step 2 lets through and 4 correct pilot changes, for false alarms): 7 calls, waiting for approval. In one of the 3 decoys (`wh_location`) the offline compiler did not cite the "Locations" section, so the reviewer will not see that rule. That retrieval gap is recorded, not tuned away before the measurement.

## Consequences

- A test file's old version runs once more on a passing suite when tests were changed. On a suite that already failed, it is skipped.
- A narrowed test run now accepts any test module that exists inside the repository, not only ones present at scan time, so the twin file can run. The property is unchanged: a narrowed run executes nothing the full command would not collect (`tests/test_rules.py`).
- Dogfooding found `Tests-edited` firing on a deliberate behavior change in JAMNIK's own tests. That is the intended behavior. Its cost is one look by the user.
