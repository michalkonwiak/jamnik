# Model resource policy

Model calls spend the maintainer's OpenAI and Anthropic subscription limits. Benchmarks drained both limits in December 2026 and stopped all work. Since then, model calls are a budget the maintainer approves. Agents do not spend them by default.

## Rules

1. **No model-backed benchmark or eval without the maintainer's approval.** This covers `evals.bench run`, `evals.compiler_eval` with a model backend, `evals.adversarial`, and any script that calls `claude` or `codex`. The approval names a number of calls.
2. **No parallel model calls.** Model-backed evals run with `--workers 1`. Agents do not start subagents or delegates on their own.
3. **No repeats at this stage.** Run an eval once. Repeats (`--repeats` above 1) need explicit approval.
4. **Reuse results.** Do not rerun a finished experiment. Read the records in `evals/results/` and the summaries in `docs/OUTCOME-BENCHMARK.md`.
5. **Deterministic work runs locally and freely:** unit and integration tests, ruff, pyright, `evals.bench validate`, `evals.bench report`, and `evals.compiler_eval` with the offline backend.
6. **When a check needs a model, use the smallest representative set,** such as one or two cases that exercise the change. Report which cases ran and why they represent the change.
7. **Full comparative benchmarks are a separate stage** that starts after the maintainer accepts its plan and call budget.
8. **Read selectively.** Start from `docs/STATE.md` and the doc for the area you are changing. Read the parts of a file you need, not the whole tree.
9. **Leave a resumable state.** After each finished stage, update `docs/STATE.md`: what is done, the measured results with their commands, the decisions taken, and the next tasks.

## Enforcement

`evals/quota.py` enforces rules 1 to 3 for the eval entry points. A model-backed run refuses to start unless `JAMNIK_LLM_BUDGET` is set to at least its planned number of model calls, and it refuses any `--workers` value other than 1. The planned count is an upper bound that includes clarification resumes and recompiles. The offline backend is not gated.

```sh
JAMNIK_LLM_BUDGET=2 uv run python -m evals.compiler_eval -b codex -m gpt-6.2-sol   # refuses: 12 calls planned
```

The test suite makes no model calls. `tests/test_bench.py` checks the gate.

## Compiler changes

The rule in `AGENTS.md` asks for a compiler eval before and after a change to `compiler.SYSTEM`, `compiler.Draft`, `repo.search`, or `policy.py`. Under this policy that means:

- Every change: the offline eval and the unit tests. Both are free.
- A change to model-facing prompt or schema: one model run on the cases the change targets, within an approved budget. Compare it with the latest committed result for those cases.
- Full three-repeat evals belong to the benchmark stage.
