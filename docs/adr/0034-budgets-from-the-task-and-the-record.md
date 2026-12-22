# 0034. Three limits, a proposal with its reasons, and no promise a CLI cannot keep

Status: accepted, 2026-12-22. Replaces decision 4 of [ADR 0030](0030-token-accounting-and-run-budgets.md).

## Context

Each mode had one fixed token budget. It was the same for a 40-file project and a 16,000-file one, ignored what earlier runs had used, and was the only limit there was.

## Decision

1. **Three limits, never converted into each other.** Tokens processed (every run has one), cost, and the size of the conversation. The last two apply only when the user sets them.
2. **The token figure is a proposal with its reasons.** It starts from the mode and is scaled by the size of the project, a high-risk change, the number of requirements, and the reasoning effort. Every factor is shown with the figure.
3. **The record takes over.** After five finished runs of the same mode and provider in a project, the figure is what nine in ten of them stayed under, times 1.5, held between a quarter and three times the mode's starting figure.
4. **The user decides.** `jamnik limits` sets ceilings for every run, everywhere or for one project. A figure chosen for one run goes past them. A run that reached a limit goes on only when the user says so, and with the amount they allow.
5. **What a limit can do depends on the CLI, and JAMNIK says which:**

| Limit | Claude Code | Codex |
| --- | --- | --- |
| Tokens | Stops inside a turn, at a tool result | Between turns; one turn can go past it |
| Cost | Claude Code stops itself, by its own estimate | Not reported, so a run with a cost limit does not start |
| Conversation | Stops inside a turn | Codex summarizes its conversation at that size and goes on (`model_auto_compact_token_limit`) |

6. **Weights of token kinds are shown, not used.** Input read again from the cache costs less than new input, but the ratio depends on the provider and the plan, and JAMNIK keeps no price list. A user who cares about money sets a cost limit where the CLI reports cost.

## Consequences

- The starting figures and the factors are judgment. Nothing shows yet that a proposal stops fewer good runs or more bad ones than the fixed figure did.
- The limits of the model itself (its context window) are not used: neither CLI reports them in a form JAMNIK reads.
- The Claude Code column rests on its documentation and on fakes. The two Codex rows about tokens and conversation were checked with Codex CLI 0.179.0 and a scripted model.
