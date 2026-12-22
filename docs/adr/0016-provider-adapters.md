# 0016. Provider adapters: documented interfaces, checked before use, never worked around

Status: accepted, 2026-12-21. Decision 5 amended by [ADR 0025](0025-model-choice-and-call-ledger.md): two read-only App Server methods are in use. Its adoption for agent turns was turned down in [ADR 0035](0035-one-conversation-from-question-to-change.md).

## Context

JAMNIK drives two products it does not control: Claude Code (`claude -p`) and the Codex CLI (`codex exec`). Each can change in a release: a flag disappears, an output format changes, a sign-in method is withdrawn, or a provider's terms change what a third-party tool may do (ADR 0012, `docs/PROVIDER-COMPLIANCE.md`). JAMNIK must keep working where the providers allow it, and stop with a clear explanation where they do not.

The integration options, checked on 2026-12-21:

- **`codex exec`**: documented for scripts and non-interactive use ([Non-interactive mode](https://developers.openai.com/codex/non-interactive-mode)). Used today.
- **Codex App Server** (`codex app-server`): JSON-RPC over stdio, "the interface Codex uses to power rich clients" ([App Server](https://developers.openai.com/codex/app-server)). It has managed login modes (`apiKey`, `chatgpt`, `chatgptDeviceCode`), `account/read`, and `account/rateLimits/read`. Codex CLI 0.177.4 labels the command `[experimental]` in its own help, and the schema it generates (`codex app-server generate-json-schema`) lists 110 client methods. The documentation points automation and CI at the Codex SDK.
- **`claude -p`**: documented for programmatic use ([Run Claude Code programmatically](https://code.claude.com/docs/en/headless)). Used today.
- **Claude Agent SDK**: documented, but third-party products may not offer claude.ai login through it without approval (P-10). API key only.

## Decision

1. **Adapters stay thin and separate.** `agents.CodexAgent` and `agents.ClaudeAgent` build the command line; `providers.launch` checks it against ADR 0012 and starts it; `failures.classify` turns provider errors into kinds the user can act on. Nothing else in JAMNIK knows a provider flag.
2. **Check before use, from the CLI itself.** `capabilities.probe` reads each CLI's `--help` for the subcommands JAMNIK uses and compares it with the flags the adapters pass. The list is derived from the adapters, so it cannot drift. Sign-in comes from the CLI's own status command (`claude auth status`, `codex login status`). `jamnik doctor` and the desktop readiness panel show a missing flag or a signed-out CLI with the fix. No model is called.
3. **A change stops the run with an explanation.** An option the CLI no longer accepts fails the run with the kind `unsupported`, pointing to `jamnik doctor`. JAMNIK never retries with other flags, never patches or wraps the CLI, and never switches sign-in methods.
4. **Data minimisation.** The probes keep only whether the CLI is signed in and the method name it reports. Email, organization, and plan fields that `claude auth status` prints are dropped on read.
5. **Codex App Server: prepared for, not adopted yet.** It is the officially supported interface for rich clients and would give JAMNIK structured events, approvals, and account status without parsing text. It is marked experimental in the installed CLI, and the documentation points automation at the Codex SDK. JAMNIK adopts it once it is no longer experimental, under these rules:
   - managed login modes only, with sign-in completed in Codex's own flow; never `chatgptAuthTokens` (forbidden in shipped code by the compliance test);
   - `codex exec` stays the default until a real session through the App Server has been approved and run;
   - its turns are tested on fakes first, like the current adapters.
6. **Claude Code: CLI only.** JAMNIK keeps using `claude -p` with the user's own sign-in. An Agent SDK adapter would use API key authentication only, unless Anthropic approves otherwise in writing.
7. **Terms come first.** If a provider's terms or documentation stop allowing an integration, the adapter is removed or limited to what is allowed, and the change is recorded in `docs/PROVIDER-COMPLIANCE.md`. Questions JAMNIK cannot answer from public sources go to the providers (`docs/legal/PROVIDER-QUESTIONS.md`).

## Consequences

- A CLI release that removes a flag JAMNIK uses shows up in `jamnik doctor` before any run, and a run that hits it fails with an explanation instead of an unclassified error.
- Probes run the CLIs' `--version`, `--help`, and sign-in status commands. They take under a second on the maintainer's machine and send no prompt to a model. Whether a status command contacts the provider's servers is the CLI's own behavior; JAMNIK does not control it.
- Adopting the App Server later changes one adapter, not the loop, the protocol, or the app.
- Tests use fake CLIs (`tests/test_capabilities.py`). The probes were run once against the installed Claude Code 2.1.346 and Codex CLI 0.177.4 on 2026-12-21: no missing flags, both signed in.
