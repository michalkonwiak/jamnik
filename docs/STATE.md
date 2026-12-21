# State

Start a session here. Update this file after each finished stage. Rules for model calls: [RESOURCE-POLICY.md](RESOURCE-POLICY.md).

## Where things stand (2026-12-21)

- **M0, prompt compiler: done.** `jamnik compile`, `run`, `log`, `install`, and the Claude Code hook. `TaskSpec` IR with grounding diagnostics J000 to J008.
- **Business context: done.** Doc sections (`docs/*.md`, ADRs, README) reach the compiler as citable facts `D1`, `D2`, .... Numbers in a doc-backed rule must come from the cited section. Fact citations may carry their source (`F5 (AGENTS.md)`).
- **M1, outcome benchmark: tooling done, full run deferred.** `evals/bench.py` runs 4 arms (raw, jamnik, pstack, jamnik+pstack) on 25 validated tasks in 5 fixture repos. Partial results are in [OUTCOME-BENCHMARK.md](OUTCOME-BENCHMARK.md). The full run waits for the owner's approval and call budget.
- **Resource policy: in force.** `evals/quota.py` gates model-backed evals on `JAMNIK_LLM_BUDGET` and refuses more than one worker.

## What the measurements say

- Every arm passes every completed task on Sonnet and on `gpt-6.2-sol`. The fixture tasks do not separate the arms on correctness.
- On Sonnet the JAMNIK spec cut the executor's tokens (about 157k against 179k for raw). On Codex, with compile tokens counted, JAMNIK used more tokens (+63.6k per task, 95% CI 27.7k to 102k) and more time (+33.6 s) than raw.
- The compile call is the cost to cut: about 8 s on Sonnet and 16 to 17 s on Codex, plus its input tokens.
- Compiler eval on Codex, after the doc-grounding fix: kind accuracy 1.00, file recall 1.00, question precision 0.889, question recall 0.833 (`evals/results/compiler-codex-6.2-sol-medium-after.json`).

## Decisions

- Agent CLIs are the model backends (ADR 0002). The benchmark executor is Codex. The owner barred Claude for benchmark runs on 2026-12-20.
- Hidden tests and reference solutions live outside the agent's repository. `evals.bench validate` checks that each hidden test fails on the base repo and passes on the reference.
- An agent run that changes no file counts as a clarification, which is one intervention.

## Next tasks

1. **Compile cost (M2, first):** measure the compile prompt size offline per fixture and request, then size the repository map and doc budget to the repository instead of fixed 24k and 8k character budgets. Verify with the offline eval and tests. A model check needs a budget of a few calls.
2. **`jamnik verify` (M2):** read the last `TaskSpec` for the repo, run its known commands and Definition of Done checks, and store an evidence bundle (command, exit code, output tail, diff hash, time). Give each acceptance criterion a verdict: confirmed, refuted, or inconclusive. Deterministic, no model.
3. **MCP server (M2):** expose `compile` and `verify`.
4. **Benchmark stage (needs approval):** the full 4-arm run and harder tasks that separate the arms. Plan and call budget go to the owner first.

## Commands

```sh
uv run ruff format . && uv run ruff check . && uv run pyright && uv run pytest   # free
uv run python -m evals.compiler_eval                                              # offline, free
uv run python -m evals.bench validate                                             # free, no model
uv run python -m evals.bench report evals/results/<file>.jsonl                    # free
```
