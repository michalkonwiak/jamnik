# Privacy

JAMNIK runs on your computer. It has no server and no account, and it sends no telemetry. The maintainer receives no data from your use of JAMNIK.

This notice describes how the software behaves. It is not a legal assessment of your use of it. For the regulatory analysis, see [PROVIDER-COMPLIANCE.md](PROVIDER-COMPLIANCE.md), findings P-22 to P-26. Last reviewed: 2026-12-21.

## What leaves your computer

Only what the agent CLIs send. JAMNIK starts `claude` (Claude Code) or `codex` (Codex), and the CLI sends what it needs to the provider:

- your request,
- the spec that JAMNIK compiled from it,
- the files the agent reads in the run's worktree,
- the output of commands the agent runs.

The CLI does this under your account, with the provider's terms and data settings:

- Anthropic: [Claude Code data usage](https://code.claude.com/docs/en/data-usage). With a consumer plan (Free, Pro, Max, Ultra), your chats and coding sessions may be used for training when the model-improvement setting is on.
- OpenAI: the data controls of your ChatGPT workspace, or the [API data policies](https://openai.com/policies/) when the CLI is signed in with an API key.

JAMNIK cannot see or change these settings. Review them before you run an agent on code that contains personal data or confidential material.

Opening the model picker or the usage limits in the app, or running `jamnik models`, asks the Codex CLI for its model list and your plan's limits. The CLI may contact OpenAI for the answer. No prompt or code is sent. JAMNIK keeps the windows and reset times on screen only and drops the account identifiers.

The Pull requests view runs your GitHub CLI (`gh`), which contacts GitHub under your account to read pull requests, CI results, and comments. JAMNIK sends a pull request, a comment, or a reply only when you press the button for it, with the text on the screen. The proposed description names checks, tests, and verdicts, not their output. **Review** in a pull request sends its title, description, diff, and the project rules it cites to the provider you chose for reviews.

The offline compile and the Claude Code prompt hook make no model call. The hook makes one only when your prompt starts with `jj `.

## What JAMNIK stores, and where

Everything is in `$JAMNIK_HOME`, which defaults to `~/.local/state/jamnik`.

| Data | Where | Contains |
| --- | --- | --- |
| Compile history | `jamnik.db`, table `compiles` | Your requests and the specs compiled from them |
| Runs | `jamnik.db`, table `runs`, plus `logs/` and `traces/` | Run state, the agent's last messages, token counts, check output, phase timings |
| Evidence | `jamnik.db`, table `evidence` | Check results for each criterion |
| Model calls | `jamnik.db`, table `calls` | One row per call: role, provider, model, token counts, the CLI's cost estimate, time. No prompt and no code. |
| Model settings | `jamnik.db`, table `settings` | Your provider, model, and effort choices, global and per project |
| Memory | `jamnik.db`, table `memory` | Facts you confirmed about a repository. Values that look like credentials are refused. |
| Projects | `jamnik.db`, table `projects` | Paths of repositories you opened |
| Workspace trust | `jamnik.db`, table `trust` | For each repository you trusted: its check commands, a hash of its agent configuration, and when you trusted it |
| Pictures you attach | `attachments/` | A copy of each, for 30 days. Codex sends it to its provider with the message |
| Worktrees | `worktrees/` | A git worktree per run, until you take or drop it |

The desktop app also keeps the selected project, the theme, panel widths, and your run and reading preferences in its web storage.

The directory is readable only by your user (mode `0700`), and the database file is mode `0600`. JAMNIK resets these permissions every time it opens the store. The database is not encrypted, so it relies on your macOS account and FileVault.

The agent CLIs keep their own session files under `~/.claude` and `~/.codex`, under the providers' rules. JAMNIK does not read them.

## What JAMNIK never does

- It never reads, stores, or forwards your Claude or OpenAI credentials. The CLIs sign you in through their own flows.
- It never passes your provider API keys to the test and lint commands it runs to verify a change. Commands that the agent runs inside its own session inherit the CLI's environment. To keep keys out of those commands, sign the CLI in through its own login rather than with an environment variable.
- It never includes `.env` files, private keys, or credentials files in repository scans, diffs, or change hashes.
- It never opens a network connection of its own. Fetch, pull, and push in the app run `git` against the remote you configured, when you click them; a push shows its target first. Pull requests go through `gh`.

`tests/test_provider_compliance.py` checks each of these rules on every change.

## Repositories you add

JAMNIK runs nothing from a repository until you trust it (`jamnik trust`, or Trust in the app). Trusting a repository lets JAMNIK run its check commands, and lets a Claude Code run there execute the hooks in its `.claude/settings.json`. The trust prompt lists both first. Only trust repositories you would run tests for yourself. See [SECURITY-MODEL.md](SECURITY-MODEL.md).

## Deleting your data

- One run's change: **Drop** in the app, or `jamnik runs drop <id>`. This removes the run's worktree and branch. The run's record stays in the database.
- One memory: `jamnik memory forget <id>` stops using it. The audit log keeps its text, so `revert` can restore it, until you delete the store.
- Everything: quit the app, then delete `$JAMNIK_HOME` (`rm -rf ~/.local/state/jamnik`).
- Data at the providers: use your Anthropic or OpenAI account settings. JAMNIK cannot delete it.

## GitHub

Issues, discussions, and pull requests on GitHub are covered by GitHub's privacy statement. To report a security problem privately, see [SECURITY.md](../SECURITY.md).
