# 7. Offline compile by default; the orchestrator verifies, not the agent

Status: accepted, 2026-12-21. Supersedes the default backend in ADR 0006; the Sonnet choice still applies when a model compile is requested.

## Context

On the partial Codex benchmark, with compile tokens counted, the JAMNIK arm used 63.6k more tokens per task than the raw prompt (paired 95% interval 27.7k to 102k) and took 33.6 s longer, with no gain in pass rate (`docs/OUTCOME-BENCHMARK.md`). JAMNIK is meant to make agents more efficient, so this overhead is an architectural defect. Reading the archived artifacts, with no new model calls, shows three causes:

1. **A model compile through an agent CLI.** One Codex compile carried about 19,100 input tokens for a JAMNIK prompt of about 1,300 estimated tokens (`evals/results/adversarial-codex-6.2-sol-medium.json`, `usage`). Most of it is the CLI's own harness, and the user's plugins and MCP servers until `7df40fe`. A clarification doubles it. The call took 10 to 35 s.
2. **Process steps the agent was told to perform.** The Definition of Done asked for a final report with every command and its output, and the policy asked for an independent review at medium risk. Each extra agent turn resends the whole context, which matches the JAMNIK arm's 1.5 to 3.5 times higher output tokens. This link is inferred from the tables and the token counts, not measured step by step.
3. **Verification done twice.** The agent proved its work in prose, and `jamnik verify` now collects the same evidence deterministically, for free.

## Decision

- `jamnik compile`, `jamnik run`, the hook, and the MCP `compile` tool compile offline by default. A model compile is opt-in (`-b claude|codex`, or the `jj ` prefix in the hook). The executing agent is already a model and resolves ambiguity in its own session.
- The offline spec points to the business rules: up to three doc sections that match the request, listed by path, line, and heading, without copying their text.
- The Definition of Done asks for one combined check command and a short report. It tells the agent the checks are re-run independently. Medium risk no longer asks the agent for a review. High risk keeps the plan, the reversibility rule, and the review.
- Verification and review belong to the orchestrator: `jamnik verify` now, and the review loop in M3, which runs a reviewer only when a check is refuted or the risk is high.
- The benchmark gains a `jamnik-offline` arm, so the next approved run compares the new default with the archived model-compile arm on the same tasks.

## Consequences

- Measured offline (`uv run python -m evals.prompt_size`): the default spec for a benchmark task is 367 estimated tokens. The archived model-compiled spec averaged 741, plus about 19k tokens for the compile call. The default path makes no compile call.
- Measured with the maintainer's approval, one call per arm (`evals/compile_cost.py`, `evals/results/compile-cost-codex-6.2-sol-medium-20261221.json`): the same Codex compile used 19,420 input tokens with the user's config loaded and 16,842 after `7df40fe` (13% fewer). Time did not improve (14.0 s and 16.8 s, one observation each). Even isolated, a Codex compile costs about 17k input tokens, mostly the CLI's own harness, which is why the default is offline.
- One real headless run per CLI on a fixture bugfix, offline compile (`evals/results/headless-real-20261221.json`): Codex 140,810 tokens and 30 s, Claude Code 154,948 tokens, $0.19, and 17 s. Both verified in one turn, and JAMNIK's own overhead was zero model tokens. There is no raw-prompt run on the same day to compare with, so the saving against raw is an estimate.
- The effect on the agent's own tokens and pass rate is an estimate until the benchmark stage runs the `jamnik-offline` arm.
- With offline as the default, its file selection decides what the agent reads first. `evals/context_eval.py` measures it for free against the benchmark's reference solutions (25 tasks): recall rose from 0.567 to 0.88 after the Polish glossary and exact-identifier matching in `Repo.search`. Those rules were tuned after reading misses from every split, so the number is in-sample. On real pull requests the same search found 48% of the files; [ADR 0033](0033-starting-points-by-function.md) replaced it.
- The offline compiler has no model judgment: no paraphrased requirements, no assumptions, no questions. A request that needs those is what `-b` and `jj ` are for. If the benchmark shows the model compile buys pass rate on ambiguous tasks, the default can switch per risk level without changing the IR.
