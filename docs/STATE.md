# State

Start a session here. Update this file after each finished stage. Rules for model calls: [RESOURCE-POLICY.md](RESOURCE-POLICY.md).

## Where things stand (2026-12-21)

- **M0, prompt compiler: done.** `jamnik compile`, `run`, `log`, `install`, and the Claude Code hook. `TaskSpec` IR with grounding diagnostics J000 to J008.
- **Business context: done.** Doc sections (`docs/*.md`, ADRs, README) reach the compiler as citable facts `D1`, `D2`, .... Numbers in a doc-backed rule must come from the cited section. Fact citations may carry their source (`F5 (AGENTS.md)`).
- **M1, outcome benchmark: tooling done, full run deferred.** `evals/bench.py` runs 4 arms (raw, jamnik, pstack, jamnik+pstack) on 25 validated tasks in 5 fixture repos. Partial results are in [OUTCOME-BENCHMARK.md](OUTCOME-BENCHMARK.md). The full run waits for the owner's approval and call budget.
- **Resource policy: in force.** `evals/quota.py` gates model-backed evals on `JAMNIK_LLM_BUDGET` and refuses more than one worker.
- **M2, verification and evidence: done, one model check pending.**
  - `jamnik verify` runs the repository's own Definition of Done commands and known criterion commands, gives each check a confirmed, refuted, or inconclusive verdict, and stores an evidence bundle (`src/jamnik/verify.py`).
  - `jamnik mcp` serves `compile` (offline by default) and `verify` over stdio (`src/jamnik/mcp_server.py`).
  - Compile cost: the Codex compile no longer loads the user's plugins and MCP servers, and the repository map summarizes large trees by directory. Offline, `evals/prompt_size.py` shows the compile prompt on this repository at 7.2k estimated tokens, down from 8.2k. Fixture prompts are unchanged.
  - Fixed: `git status` parsing cut the first changed path (`.gitignore` became `gitignore`).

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

1. **Model check of the compile-cost changes (needs a budget of 2 Codex calls):** compile one benchmark request before and after `7df40fe` and compare input tokens and seconds. It shows how much of a Codex compile was the user's config.
2. **M3, execute and review loop:** `jamnik run --headless` in a worktree, then `verify`, then a reviewer with fresh context on refuted criteria, within a cost cap. Checkpoints in SQLite and OpenTelemetry spans. Build and test it with fake agent CLIs, no model calls.
3. **Client registration:** try `jamnik mcp` in Claude Code, Codex, and Cursor (the owner's sessions, no extra eval calls).
4. **Benchmark stage (needs approval):** the full 4-arm run and harder tasks that separate the arms. Plan and call budget go to the owner first.

## Commands

```sh
uv run ruff format . && uv run ruff check . && uv run pyright && uv run pytest   # free
uv run python -m evals.compiler_eval                                              # offline, free
uv run python -m evals.bench validate                                             # free, no model
uv run python -m evals.bench report evals/results/<file>.jsonl                    # free
uv run python -m evals.prompt_size                                                # free, compile prompt size
jamnik verify                                                                     # runs repo checks, no model
```
