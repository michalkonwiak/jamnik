# 0020. The product is verified delegation; the compiler serves it

Status: accepted, 2026-12-22

## Context

JAMNIK began as a prompt compiler: turn a rough request into a grounded spec, then hand it to the agent (ADR 0001). Later it gained a headless loop, verification, trust, a check sandbox, memory, and a desktop app. The product description still led with the compiler.

The evidence collected so far:

- **Spec as prompt:** no measured gain. In 249 completed benchmark trials (Sonnet 68 and Codex 49 in `evals/results/`, plus 132 pilot trials kept only locally in `evals/outcome/runs/`), every arm passed the hidden tests, except where JAMNIK's compiler asked questions. There the JAMNIK arms' first-pass rate fell to 0.5 to 0.83, against 1.0 for raw prompts.
- **Model compile:** on Codex it added 63.6k tokens and 33.6 s per task (paired 95% intervals 27.7k to 102k and 28.1 to 39.8 s), with nothing gained.
- **Silent failures:** computed afresh from the same 249 trials (`evals.bench report`, 2026-12-22), every arm had zero. No trial reported done while the hidden or original tests failed. The fixture tasks leave nothing for verification to catch.
- **The headless loop was never benchmarked.** The loop is the part an agent cannot do for itself: an outside process judges the work, the main tree stays isolated, baseline failures are told apart, and the user keeps or drops the result. The benchmark measured only prompt arms.

A skill, an MCP server, or an `AGENTS.md` file is input that the agent may follow, ignore, or never call. None of them runs after the agent decides it is done, and none can withhold a commit. That gap is JAMNIK's reason to exist.

## Decision

1. JAMNIK's product is **verified delegation**. An engineer hands a task to the agent they already use and gets back a change in an isolated worktree, with a verdict decided by the repository's own checks, the evidence, and a one-step take or drop. Docs, README, and onboarding lead with this.
2. The compiler serves verification. Its job is the criteria, the scope checks, and the pointers that the loop and the agent need, at the smallest size that does the job. Offline compile stays the default.
3. Model compile and the Claude Code hook stay opt-in and experimental. Neither is presented as a benefit until a benchmark shows one. If the hard-task benchmark ([VALIDATION.md](../VALIDATION.md)) shows no gain from model compile, it is removed.
4. The benchmark gains a `jamnik-loop` arm and a trust-in-done metric: silent failures and done precision. JAMNIK's claims are judged on tasks with headroom, where raw agents sometimes fail; the current fixtures are a smoke and cost-overhead set.
5. `jamnik runs stats` shows each user what verification did in their own repositories: checks that caught the agent's work, results taken and dropped, verified results dropped, and the cost. Nothing leaves the machine.
6. A feature joins the README's list of benefits only when a measurement supports it, and the README says which ones lack one.

## Consequences

- The compiler's questions are a measured cost. Any change that adds questions needs a benchmark run showing the cost pays off.
- The roadmap puts the hard-task benchmark before any new feature ([ROADMAP.md](../ROADMAP.md)). Running it needs the maintainer's budget.
- The loop gives the agent up to two more turns than a raw prompt gets, so a loop win could come from extra turns rather than evidence. The validation plan has a control arm for this.
- Until the benchmark runs, JAMNIK claims what its tests show: it withholds "done" when the repository's checks fail, and it keeps the agent's work out of your tree until you take it. It does not claim agents get more correct.
