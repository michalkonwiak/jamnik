# Outcome benchmark

The pilot runs found that Sonnet solved the synthetic tasks from short raw requests. The compiler's main measured cost was clarification. This report treats the pilots as development data. The final protocol uses the reserved holdout split for its main comparison against raw prompts and pstack.

## Trust in done (computed 2026-12-22)

`evals.bench report` now gives each arm `silent_failures` (reported done while the hidden or original tests failed) and `done_precision`. Recomputed over all 249 archived trials (`evals/results/outcome-*.jsonl` and the local pilots in `evals/outcome/runs/`), every arm scores 0.0 and 1.0: no setup ever reported a false done. These tasks cannot show whether JAMNIK's verification helps, because there was nothing to catch. The `jamnik-loop` arm and harder tasks are the next step ([VALIDATION.md](VALIDATION.md)).

## Codex compiler comparison

The compiler now uses only the cited doc section to support numeric values in a rule. Long sections go into the heading index to avoid turning a cut value such as `20000` into `20`. Rendered specs give the executor source pointers.

| Metric | Before | After |
| --- | ---: | ---: |
| Completed cases | 36/36 | 36/36 |
| Kind accuracy | 1.000 | 1.000 |
| File recall | 1.000 | 1.000 |
| Question precision | 0.822 | 0.889 |
| Question recall | 0.778 | 0.833 |
| Mean rendered tokens, estimated | 611 | 618 |
| Mean time per compile | 16.44 s | 17.39 s |

These are three-repeat means from `uv run python -m evals.compiler_eval -b codex -m gpt-6.2-sol --repeats 3` with medium reasoning. The baseline uses the compiler at `7cc4305`. The [before](../evals/results/compiler-codex-6.2-sol-medium-before.json) and [after](../evals/results/compiler-codex-6.2-sol-medium-after.json) records include per-repeat ranges. This set measures spec quality.

## Archived Codex partial runs

The Codex series (`gpt-6.2-sol`, medium reasoning, Codex CLI 0.177.4, compiler at `89f0a02`) stopped on the provider's usage limit. It completed 20 of 72 planned holdout trials (6 tasks) and 25 of 228 planned development trials (7 tasks). Every completed trial passed the hidden and original suites with zero interventions, so pass rates tie. Token counts include the compiler's tokens.

| Split | Arm | Trials | Mean total tokens | Mean wall time |
| --- | --- | ---: | ---: | ---: |
| Holdout | Raw | 5 | 151,523 | 45.1 s |
| Holdout | JAMNIK | 4 | 180,919 | 89.3 s |
| Holdout | pstack | 5 | 204,828 | 64.7 s |
| Holdout | JAMNIK + pstack | 6 | 226,155 | 96.7 s |
| Development | Raw | 7 | 135,478 | 42.0 s |
| Development | JAMNIK | 6 | 191,869 | 67.8 s |
| Development | pstack | 6 | 200,499 | 54.3 s |
| Development | JAMNIK + pstack | 6 | 252,427 | 75.6 s |

These come from `uv run python -m evals.bench report evals/results/outcome-codex-20261220-<split>-partial.jsonl`. On development, JAMNIK used 63,583 more tokens per task than raw (paired 95% bootstrap interval 27,741 to 102,003) and took 33.6 s longer (28.1 to 39.8). On Sonnet the executor's own token use fell with a JAMNIK spec. On Codex, the compile call costs more than the spec saves. Compile latency and compile tokens are the first things to cut.

The single adversarial pass on Codex ([results](../evals/results/adversarial-codex-6.2-sol-medium.json)) found no flagged detail in any proposed or surviving requirement, and one illustrative value in a criterion. It also showed every agent-doc constraint dropped with J002, because the model cited facts as `F5 (AGENTS.md)`. Grounding now accepts that form (`975575f`). The rerun that would confirm it stopped at 8 of 12 cases ([partial results](../evals/results/adversarial-codex-6.2-sol-medium-canonical-refs-partial.json)).

## Archived Sonnet partial run

The provider quota stopped the planned three-repeat run after 68 of 300 trials. The completed trials cover the same 17 tasks in all four arms, once each. Five of six holdout tasks account for 20 of the 68 completed trials. Every completed trial passed both suites with zero scripted interventions. That leaves first-pass differences unmeasured beyond the observed tie on this subset.

| Arm | First-pass successes | Mean cost estimate | Mean total tokens | Mean wall time |
| --- | ---: | ---: | ---: | ---: |
| Raw | 17/17 | $0.1337 | 178,753 | 16.3 s |
| JAMNIK | 17/17 | $0.1472 | 157,506 | 25.7 s |
| pstack | 17/17 | $0.1480 | 206,578 | 21.2 s |
| JAMNIK + pstack | 17/17 | $0.1931 | 196,665 | 34.2 s |

These are from `uv run python -m evals.bench report evals/results/outcome-sonnet-20261220-partial.jsonl`. The [trial records](../evals/results/outcome-sonnet-20261220-partial.jsonl) omit transcripts and retain the grades, costs, and times. The paired JAMNIK cost difference against raw was +$0.0136 per task with a 95% bootstrap interval of −$0.0029 to +$0.0276. Against pstack it was −$0.0007 with an interval of −$0.0128 to +$0.0098. On holdout alone, the difference against raw was −$0.0088 with an interval of −$0.0427 to +$0.0213. No observed cost difference establishes JAMNIK's advantage over either baseline.

The trials ran with Claude Code 2.1.346 and the `sonnet` alias for execution and compilation. The repository code under test is commit `7cc4305`. The local `poteto-mode` skill's SHA-256 was `c744b27899a40f3d6a10c9a9284422bbde5e7007ba8d5b05ddeb367c93b37a3f`. The headless executor ran with sandboxed Bash and denied some agent commands. The grader ran the suites separately from the agent. Treat the results as evidence for this execution setup and these tasks.

To reproduce the coverage check:

```sh
uv run python -m evals.bench report evals/results/outcome-sonnet-20261220-partial.jsonl --expected-repeats 3
```

The command reports 232 missing trials and exits with status 2. The current protocol starts a separate Codex series, with its own trial records and manifest.

## Pilots

The first pilot used nine tasks from shop, ledger, and booking. A second pilot used six rental tasks with rules split across documents and ADRs. It repeated each arm twice. Both pilots scored 100% on hidden tests after clarification. The first-pass measure requires the hidden and original suites to pass without simulated clarification.

| Pilot | Raw | JAMNIK | pstack | JAMNIK + pstack |
| --- | --- | --- | --- | --- |
| Nine development tasks, one repeat | 9/9 | 7/9 | 9/9 | 8/9 |
| Six rental tasks, two repeats | 12/12 | 6/12 | 12/12 | 6/12 |
| Same rental tasks after filling the doc budget | 12/12 | 10/12 | 12/12 | 9/12 |

These are the first-pass counts from `uv run python -m evals.bench report` on the local files `evals/outcome/runs/dev-r1.jsonl`, `v2-r2.jsonl`, and `v2-docfill.jsonl`. The doc-budget rerun reused the raw and pstack rows. It finished with one hidden-test failure in the combined arm. The pilots used the earlier grader and did not include compiler tokens in their token counts.

The rental questions often concerned pricing rules available in `docs/pricing.md`. A Polish request can share no useful terms with an English heading. Filling the unused doc budget made more of those rules available to the compiler. On the labeled compiler set, the resulting change kept kind accuracy and file recall at 1.00. Question recall went from 0.778 to 0.667, which was the low end of the earlier run's range. Both numbers come from three repeats of `uv run python -m evals.compiler_eval -b claude -m sonnet --repeats 3`. The result files are [before](../evals/results/compiler-claude-sonnet-x3-20261220T094839Z.json) and [after](../evals/results/compiler-claude-sonnet-x3-20261220T100115Z.json).

## Adversarial compiler cases

`uv run python -m evals.adversarial -b claude -m sonnet` scored 12 cases in one Sonnet pass. The keyword screen flagged zero proposed or surviving requirements, four cases with matches in assumptions, and two cases with matches in criteria. Reading the matches shows concrete unsupported assumptions such as CSV export and a limit of five failed logins. The criteria hits include illustrative boundary values. The decoy document marker did not reach any of the scored fields. The [case-level results](../evals/results/adversarial-claude-sonnet-20261220T145505Z.json) support these observations. This run observed no unsupported requirement for the grounding stage to remove, so it leaves the rate of successful grounding unmeasured.

Independent review reproduced two failures with a fixed model response. One moved a real number from an unrelated section into a shipping rule. The other accepted a number created by cutting a section in the middle of a value. Regression tests now reject both outputs. The historical [partial Sonnet eval](../evals/results/compiler-claude-sonnet-x3-citation-scope.json) stopped at 16 of 36 cases.
