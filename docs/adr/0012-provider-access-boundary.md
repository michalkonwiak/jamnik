# 0012. Provider access: the user's own CLI, unmodified, never their credentials

Status: accepted, 2026-12-21

## Context

JAMNIK reaches Claude and OpenAI models only by running the `claude` and `codex` CLIs that the user installed and signed in to (ADR 0002). Provider terms put limits on third-party tools in this position. Anthropic does not let third-party developers offer claude.ai login, route requests through subscription credentials on behalf of their users, or collect, store, or intermediate credentials. It also requires that Claude Code run unmodified, with all of its authentication methods available. OpenAI documents `codex exec` for scripts. It says API keys are the default for automation, and that a copied ChatGPT sign-in belongs only on trusted private machines. Both providers prohibit credential sharing and getting around limits. The sources, with the dates they were checked, are in `docs/PROVIDER-COMPLIANCE.md`, findings P-01 to P-15.

Some questions are still open: whether automated use on a consumer plan is "explicitly permitted", and what a paid JAMNIK would need (P-04, P-14). The design has to stay within what is clear, and stay defensible for what is not.

## Decision

1. **No credential handling.** JAMNIK never reads, writes, copies, caches, or forwards a provider credential, token, or credential store. Sign-in always completes in the CLI's own flow.
2. **The CLI runs as published.** JAMNIK never patches, wraps, bundles, or downloads the agent CLIs. It never passes options that change how they authenticate (`--bare`, login methods, credential stores, base URLs). The child process gets the user's environment unchanged, plus `JAMNIK_INNER=1` (`providers.agent_env`).
3. **One person, one machine, one account.** JAMNIK runs agents for the person who is signed in to the CLI, on that person's machine. Hosting JAMNIK as a service for other people, sharing a sign-in, or pooling, billing for, or reselling model usage is outside the product.
4. **Limits are respected, never worked around.** A limit error ends the run, and only the user can retry. JAMNIK never rotates accounts or keys. Each run has caps on rounds, tokens, and cost. The Core runs one agent run at a time, and model-backed evals need an approved `JAMNIK_LLM_BUDGET`.
5. **Credentials stay out of repository code.** The checks JAMNIK runs to verify a change get the environment without the provider credential variables (`providers.check_env`).
6. **No sandbox bypass.** Agents run in their own worktree. Codex uses `workspace-write` and Claude Code uses `acceptEdits` with an allow-list of tools. Modes that turn off the sandbox or permission prompts entirely are not used.
7. **Rules for later integrations:**
   - Codex App Server: only the managed login modes (`apiKey`, `chatgpt`, `chatgptDeviceCode`), never `chatgptAuthTokens`.
   - Claude Agent SDK: API key authentication only, unless Anthropic approves otherwise in writing.
   - CI use: document API key sign-in, never a copied ChatGPT sign-in.
8. **Plain-text names, stated independence.** Provider and product names appear only in factual, plain text. JAMNIK shows no provider logos and uses no ™ marks. The app and the README say that JAMNIK is independent and not affiliated with Anthropic or OpenAI.

`tests/test_provider_compliance.py` enforces rules 1, 2, 5, 6, and the `chatgptAuthTokens` part of rule 7, by scanning the shipped Python, TypeScript, and Rust code and by recording real CLI invocations. `tests/test_runtime.py` enforces rule 4.

## Consequences

- JAMNIK keeps working with whichever sign-in the user chose, subscription or API key, because it does not touch either.
- The repository's own hooks in `.claude/settings.json` run during Claude Code runs. The flag that would skip them, `--bare`, also drops subscription sign-in, so adding a repository means trusting it (P-12). If Claude Code makes `--bare` the default for `-p`, as its documentation says it will, subscription sign-in stops working for JAMNIK's Claude runs. The supported answer then is API key sign-in, never a workaround in JAMNIK.
- A commercial version needs the actions listed in `docs/PROVIDER-COMPLIANCE.md` first: written answers from both providers and the Commercial Terms where they apply. This ADR does not decide those questions.
