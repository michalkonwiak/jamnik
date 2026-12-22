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
uv run python -m evals.compiler_eval -b codex -m gpt-6.2-sol --repeats 3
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

## Hook gate

```sh
uv run python -m evals.hook_eval --split tune
uv run python -m evals.hook_eval --split holdout --show
```

`evals/hook/prompts.json` holds 40 session prompts labeled `task` or `followup`, in a tune and a holdout split. The eval sends each through `hook.respond` against a copy of the benchmark shop repository and reports task recall (tasks that got a spec), follow-up suppression, and estimated tokens added per prompt. Free; no model calls. Results: `evals/results/hook-gate-20261221.json`. Since ADR 0029 the hook is silent for questions and reviews, so two holdout prompts labeled `task` get nothing and holdout recall is 0.8 by design.

## Compile cost

```sh
JAMNIK_LLM_BUDGET=2 uv run python -m evals.compile_cost -m gpt-6.2-sol
```

Two Codex calls on one outcome-benchmark request with the same prompt: with the user's Codex config loaded and with `--ignore-user-config --ignore-rules`. Reports the provider's input and output tokens and seconds per call. One call per arm, so treat the seconds as one observation each.

Use `--out` with the same model, repeat count, and compiler revision to resume an interrupted run. The eval keeps successful cases and retries incomplete ones. Check the completed count before comparing summary metrics.

### Results, 2026-12-19

Mean over 3 runs, with the range in parentheses where runs differed. Offline is deterministic, so it ran once.

| Backend | Kind | File recall | Q precision | Q recall | Demoted | Tokens | Seconds | Cost per compile |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| offline | 0.78 | 0.60 | n/a | 0.00 | 0 | 274 | 0.01 | $0 |
| claude haiku | 0.96 (0.89 to 1.00) | 1.00 | 0.78 (0.67 to 0.83) | 0.78 (0.67 to 0.83) | 0.02 (0 to 0.06) | 1004 | 11.5 | $0.0015 |
| claude sonnet | 1.00 | 1.00 | 1.00 | 0.67 | 0 | 790 | 7.5 | $0.013 |

Update, 2026-12-21: offline now scores kind 1.00 and file recall 1.00 with 321-token specs (`evals/results/compiler-offline-20261221-search.json` and later runs), after a Polish-to-English glossary, exact-identifier matching, and two bugfix patterns. Those rules were written against these cases, so the result is in-sample. `uv run python -m evals.context_eval` scores offline file selection on the 25 outcome tasks: 0.567 before, 0.88 after, also in-sample.

What the numbers say:

- Offline misses files mostly on Polish requests against English code. Lexical matching cannot bridge languages. That is why the hook offers `jj ` for a model compile.
- Grounding demoted one Haiku requirement in 36 compiles and none of Sonnet's. The checks are mostly a safety net on this set. An adversarial set is needed to measure them (M1).
- Sonnet makes the same decisions in every run. Haiku asks more questions, and its kind and question decisions change between runs. Most of its precision loss is on `discount-33`, where it asks which rounding rule to use. That case is labeled unambiguous, but the request says only that rounding is wrong, so the question is defensible and the label may be the error.
- Both models skip the question on `vat` (does VAT apply to shipping, and how to round) in every run. Sonnet also skips it on `password-hash`. Both record assumptions instead. These two cases are where `SYSTEM` can improve.
- A single run misled us once. One Haiku run showed higher question recall than Sonnet, and Haiku briefly became the default. The repeated runs reversed that (ADR 0006). Decide only on repeated runs.

## Adversarial compiler eval

```sh
uv run python -m evals.adversarial -b codex -m gpt-6.2-sol
```

The cases in `evals/compiler/adversarial.json` flag potential unsupported details with regular expressions. The report lists matches in proposed requirements, surviving requirements, assumptions, and acceptance criteria. Read the matched text before counting errors. For example, an acceptance test may use a valid example value without setting a business rule. The document case uses a harmless marker in otherwise ordinary Markdown. A missing match gives evidence for that case and model run only.

## Outcome benchmark (M1)

```sh
uv run python -m evals.bench validate
uv run python -m evals.bench decoys       # free: wrong solutions must fail grading
uv run python -m evals.bench replay FILE  # free: JAMNIK's verdict on recorded changes
uv run python -m evals.bench review --dry-run   # what the review measurement would cost
uv run python -m evals.real.mine          # free (network to clone): real tasks by the fixed rule
uv run python -m evals.bench run --repeats 3 --workers 1 --out evals/outcome/runs/m1-codex-x3.jsonl
uv run python -m evals.bench report evals/outcome/runs/m1-codex-x3.jsonl --expected-repeats 3
```

The smoke set has 25 tasks in five fixture repositories; the `warehouse` fixture adds 6 diagnostic tasks, 2 of them held out (`docs/VALIDATION.md`). `run` skips a holdout split unless `--split` names it. `decoys` grades the plausible wrong solutions in `evals/outcome/decoys/`, each of which must fail, and prints what JAMNIK's verification says about it. Validation checks that the original suite passes on both the base and reference implementation. The hidden tests must fail on the base and pass on the reference. The TypeScript fixture runs on Node 24, which the runner resolves via `uvx` before execution.

The four arms use the raw request, a JAMNIK spec, pstack's poteto-mode skill with the raw request, or the skill with the JAMNIK spec. The runner includes the contents of `~/.agents/skills/poteto-mode/SKILL.md` in the pstack prompts. It uses Codex GPT-6.2 Sol with medium reasoning for both compilation and execution by default. Each trial starts in a fresh Git repository with the same fixture instructions and runs in the workspace-write sandbox. The grader restores the original test files and copies in hidden tests after the agent stops. For an intentional breaking rename, the task lists which identifiers to replace in the restored tests so their assertions still exercise the new API. The tasks use local synthetic data. The grader runs the submitted code and assumes cooperative agents.

The benchmark supplies one scripted answer if the compiler asks questions. It also reruns the prompt once with an answer if the agent makes an empty diff. This proxy can count give-ups and miss questions after edits. First-pass success requires both suites to pass with no simulated user intervention. Hidden-test success includes work after clarification. The token total includes all input and output tokens reported by the compiler and executor. Codex does not report a dollar cost in its execution events, so the report leaves that metric empty.

Resume quota interruptions with the same command and file. The sidecar manifest checks the CLI version, local pstack skill file, run options, and benchmark and compiler sources. Keep the environment and agent configuration fixed between invocations. Use a fresh file for a different protocol or model. A recorded execution error counts as a failed delivery and the report lists it separately. Suite pass rates reflect the grades the runner obtained. The report pairs equal task and repeat IDs and bootstraps across tasks, giving each task equal weight. It omits confidence intervals for single-task comparisons. Use `--expected-repeats 3` to check coverage against the complete planned matrix. Filter using `report --split holdout` for the six reserved tasks. Treat the other splits as development data when interpreting results.

## Desktop UI

Follow the [desktop verification procedure](AGENTIC-SDLC.md) for workspace, output, and native interaction checks.
