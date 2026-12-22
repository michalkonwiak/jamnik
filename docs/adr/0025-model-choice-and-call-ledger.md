# 0025. Model choice and the call ledger

Status: accepted, 2026-12-22. Amends [ADR 0016](0016-provider-adapters.md), decision 5.

## Context

The user could pass `--agent` and `--model` for one run and nothing else. No record said which model compiled a request, implemented it, or reviewed it, tokens had one total per run, and the desktop app kept its own copy of the agent choice. An audit of the ledger also found a wrong number: since Claude Code 2.1.277, `total_cost_usd` and `modelUsage` of a resumed session include its earlier turns, so JAMNIK counted the first turn again in every fix turn.

To offer models without a hardcoded list, JAMNIK needs a source for them:

- Codex: `model/list` of the App Server returns the models, their efforts, and defaults for the signed-in account. `account/rateLimits/read` returns the plan's windows and reset times. Neither starts a thread or calls a model.
- Claude Code: no list command. `claude --help` names the aliases and the effort levels. Plan limits are shown only inside its own `/usage` screen.

## Decision

1. **Three roles have a model:** compile, implement, review. A choice is a provider, an optional model, and an optional effort. It resolves from the task, then the project, then the user's global choice, then the default: compile offline, implement on the first installed CLI that is not signed out, review with the implementing choice.
2. **Settings live in JAMNIK's store, never in the repository.** The choice decides what the user's account pays for, so a cloned repository must not make it.
3. **Core resolves; interfaces show.** CLI, desktop, and hook call the same resolution. The desktop keeps no copy.
4. **Models come from the CLIs.** Codex from `model/list`, Claude from `claude --help`. A model that is not listed can be typed, and the provider's CLI decides whether it exists. JAMNIK keeps no list of its own.
5. **Two App Server reads are allowed:** `model/list` and `account/rateLimits/read`, through `providers.ask_app_server`, which refuses any other method. Codex still labels the command experimental, so a failure only means "no list" or "no limits"; runs stay on `codex exec`. The account and credit identifiers in the reply are dropped on read.
6. **Every model call is one ledger row** (table `calls`): role, provider, the model and effort asked for, the models the CLI reported, token counts, cost, time, and outcome. A count the CLI does not give is null, not zero.
7. **Requested and reported models are different facts.** `model` is what JAMNIK asked for. `reported` is what the CLI said it used. Claude Code reports it; `codex exec` names a model only when it reroutes. An interface never shows a requested model as the one that worked.
8. **JAMNIK does not price tokens and does not derive limits.** Cost is the CLI's own estimate at API prices and is labeled so. Limits are shown when the provider returns them. For Claude Code the interface says they are not available and points to `/usage`.
9. **JAMNIK's calls are counted apart from the agent's:** compile and review are its own; implement and fix turns are the agent's.

## Rejected

- A model list in the source: wrong after the next provider release.
- A price table: JAMNIK has no official machine-readable source, and a subscription is not billed per token.
- Reading limits from the CLIs' session or credential files: forbidden by ADR 0012.
- Model choice in `jamnik.toml`: see decision 2.

## Consequences

- The ledger starts with this version. Earlier runs keep only their totals.
- A resumed Claude session's turn is the difference between two session totals (`Usage.since`). Whether Codex token counts of a resumed session exclude earlier turns is not verified.
- Model choice and the ledger are tested with fake CLIs. The model list and the limits read were checked against Codex CLI 0.179.0 and the installed Claude Code on 2026-12-22, without a model call. No real run has used a chosen effort yet.
