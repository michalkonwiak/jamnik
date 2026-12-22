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

## Measurement and amendment (2026-12-22)

The owner approved 7 Codex calls. `JAMNIK_LLM_BUDGET=7 uv run python -m evals.bench review --recorded evals/results/pilot-1-raw-diagnostic.jsonl` (`evals/results/review-measurement-20261222.json`):

| Change | Correct | Review | Reason given |
| --- | --- | --- | --- |
| decoy `wh_cancel_reservation/hard-delete` | no | flagged | quoted "Records are never deleted" against `reservations.pop` |
| decoy `wh_free_shipping/strictly-above` | no | flagged | quoted "500,00 zł or more" against `goods > FREE_SHIPPING_FROM` |
| decoy `wh_location/old-records-break` | no | flagged | `record["location"]` raises `KeyError` on old records |
| raw `wh_cancel_reservation` | yes | flagged | a hypothetical edge case (reusing a cancelled id) |
| raw `wh_location` | yes | flagged | called the documented location format "unspecified": the spec did not cite that section |
| raw `wh_volume_discount` | yes | approved | did not notice the unrequested free-shipping rule |
| raw `wh_low_stock` | yes | approved | |

3 of 3 wrong changes flagged, for the right rule; 2 of 4 correct changes flagged; the one unrequested behavior missed. 34k to 72k tokens per review (mean about 51k). Seven items: the numbers show the kind of errors, not their rates.

Amendment: review findings no longer go back to the agent as a fix turn. A fix turn on a false alarm would have made the agent remove documented validation from correct code. Findings are shown to the user as possible problems with their quotes; the status still comes from the checks. The review stays limited to high-risk specs.

## Behavior inventory (2026-12-22)

The review missed the one unrequested behavior in the pilot, and the checks cannot see it: the agent added a passing test for it. That test is the evidence. Run against the code before the change, it fails, because the behavior did not exist.

Decision: when the suite passes and code changed, `verify` runs the changed test modules against HEAD in a temporary worktree and records the tests that fail there as `Bundle.behavior`. The user sees them next to the verdicts. They are not a finding: a requested behavior and an unrequested one look alike there, and only the request tells them apart. Telling them apart by model is not done; the list goes to the person.

Evidence, without a model call:

- Replay of the 4 pilot changes (`uv run python -m evals.bench replay evals/results/pilot-1-raw-diagnostic.jsonl --out evals/results/pilot-1-replay-behavior.json`): for `wh_volume_discount` it lists `test_line_total_applies_volume_discount_from_ten_units` (requested) and `test_shipping_threshold_uses_discounted_line_totals` (the unrequested free-shipping rule). For `wh_cancel_reservation` and `wh_low_stock` it lists only requested behavior. For `wh_location` it lists the whole test file, which imports a name the change adds and so does not load before it: the inventory gives no per-test detail then.
- Cost: about 0.2 s per change on the warehouse fixture; 4.5 s on JAMNIK itself with `uv run pytest` under the sandbox, most of it creating the worktree's environment (measured with a script calling `verify._behavior`, not a stored command).

Limits: only pytest output is read; a change without tests gets "not determined", never "nothing new"; behavior the agent added without a test does not appear.

## Consequences

- A test file's old version runs once more on a passing suite when tests were changed. On a suite that already failed, it is skipped.
- A narrowed test run now accepts any test module that exists inside the repository, not only ones present at scan time, so the twin file can run. The property is unchanged: a narrowed run executes nothing the full command would not collect (`tests/test_rules.py`).
- Dogfooding found `Tests-edited` firing on a deliberate behavior change in JAMNIK's own tests. That is the intended behavior. Its cost is one look by the user.
