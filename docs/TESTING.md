# Testing and evaluation

Tests prove that JAMNIK keeps its contracts. Evals measure how good its output is. Both run from the repository root.

## Tests

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run pyright
```

The suite makes no model calls and runs in about one second. Tests assert behavior a user or caller can observe:

- `test_compiler.py` feeds a fixed `Draft` through a fake backend and checks every grounding rule in [CONTRACTS.md](CONTRACTS.md). Examples are a quote missing from the request, an invented threshold, a hallucinated path, and an unknown fact id.
- `test_repo.py` checks command detection with its source, secret filtering, ranking, outlines, git history, subdirectory scans, and that the outline cache never hides an edit.
- `test_cli.py` runs the CLI and the hook end to end on a copy of the fixture, including install idempotency and the recursion guard.
- `test_policy.py` checks classification on Polish and English requests and the policy tables.

`tests/fixtures/shop` is a small Python project with agent docs, a test suite, and a `.env` that must never be read. Tests copy it to a temporary directory first.

## Compiler eval

```sh
uv run python -m evals.compiler_eval --backend claude --model sonnet --repeats 3
```

`evals/compiler/cases.json` holds 12 labeled requests against the shop fixture. Each label gives the expected task kind (or none, when reasonable people disagree), the files an engineer would open, and whether the request is ambiguous enough that a question is warranted. Metrics come from the `TaskSpec`, never from the model's own report:

| Metric | Definition |
| --- | --- |
| Kind accuracy | Share of labeled cases where `spec.kind` matches |
| File recall | Share of gold files present in `spec.files` |
| Extra files | Files in the spec that are not gold. Not always wrong: tests and agent docs are often useful |
| Question precision and recall | Asking a question, scored against the `ambiguous` label |
| Demoted share | Proposed requirements removed by `J001` or `J008` |
| Tokens | Estimated length of the rendered Claude prompt |

Each run writes `evals/results/compiler-<backend>-<model>-x<repeats>-<time>.json` with a summary per repeat and the mean, minimum, and maximum of each metric. Commit result files that a decision depends on.

### Results, 2026-12-19

Mean over 3 runs, with the range in parentheses where runs differed. Offline is deterministic, so it ran once.

| Backend | Kind | File recall | Q precision | Q recall | Demoted | Tokens | Seconds | Cost per compile |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| offline | 0.78 | 0.60 | n/a | 0.00 | 0 | 274 | 0.01 | $0 |
| claude haiku | 0.96 (0.89 to 1.00) | 1.00 | 0.78 (0.67 to 0.83) | 0.78 (0.67 to 0.83) | 0.02 (0 to 0.06) | 1004 | 11.5 | $0.0015 |
| claude sonnet | 1.00 | 1.00 | 1.00 | 0.67 | 0 | 790 | 7.5 | $0.013 |

What the numbers say:

- Offline misses files mostly on Polish requests against English code. Lexical matching cannot bridge languages. That is why the hook offers `jj ` for a model compile.
- Grounding demoted one Haiku requirement in 36 compiles and none of Sonnet's. The checks are mostly a safety net on this set. An adversarial set is needed to measure them (M1).
- Sonnet makes the same decisions in every run. Haiku asks more questions, and its kind and question decisions change between runs. Most of its precision loss is on `discount-33`, where it asks which rounding rule to use. That case is labeled unambiguous, but the request says only that rounding is wrong, so the question is defensible and the label may be the error.
- Both models skip the question on `vat` (does VAT apply to shipping, and how to round) in every run. Sonnet also skips it on `password-hash`. Both record assumptions instead. These two cases are where `SYSTEM` can improve.
- A single run misled us once. One Haiku run showed higher question recall than Sonnet, and Haiku briefly became the default. The repeated runs reversed that (ADR 0006). Decide only on repeated runs.

## Outcome benchmark (M1, not built yet)

The compiler eval scores the spec. It cannot say whether agents write better code from it. M1 adds tasks with hidden tests and runs each task in four arms: raw prompt, JAMNIK spec, pstack (`/poteto-mode` plus the raw prompt), and both. Each arm runs at least 3 times per task in a fresh worktree. The metrics are hidden-test pass rate on the first attempt, regressions in the existing suite, tokens, cost, wall time, and the number of times the agent needed the user. Differences are reported with paired per-task comparisons and bootstrap intervals, not single means.
