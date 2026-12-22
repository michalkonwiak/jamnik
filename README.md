<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/hero-dark.svg?v=3">
    <img alt="JAMNIK. A very long dachshund with a pixel tail digs a hole. Check agent changes with your own tests." src="assets/brand/hero-light.svg?v=3" width="900">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/michalkonwiak/jamnik/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/michalkonwiak/jamnik/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-191919"></a>
  <img alt="Desktop app: macOS, Apple Silicon" src="https://img.shields.io/badge/desktop-macOS%20%C2%B7%20Apple%20Silicon-333333">
  <img alt="Status: pre-release" src="https://img.shields.io/badge/status-pre--release-686868">
</p>

**Your coding agent says it is done. JAMNIK checks, with your repository's own tests.**

Hand a task to Claude Code or Codex through JAMNIK. The agent works in a separate copy of your code, uncommitted work included. JAMNIK runs your repository's tests, linters, and type checks on the result, sends failures back to the agent, and gives you the diff with a verdict per check: **confirmed**, **refuted**, or **inconclusive**, with the command and output that decided it. Nothing reaches your branch until you take it.

Ask a question instead and you get the answer: one agent turn that reads your project and changes nothing. No worktree, no checks, no ceremony. When you want what the answer recommends, one click hands it to a change, and with Codex the agent goes on from the same conversation.

<p align="center">
  <img alt="The JAMNIK desktop app: a compiled Python task with its agent prompt and repository permissions" src="assets/screenshots/new-task-dark.png?v=5" width="900">
</p>

## Why

An agent's "done" is a claim made by the same process that did the work. A skill or an `AGENTS.md` file can ask the agent to run the tests; nothing makes its claim depend on them. JAMNIK sits outside the agent:

- **The repository decides.** A run is `verified` only when every check your repository defines passed. Checks that already failed before the agent started are reported as such, not blamed on it.
- **Green by weakening the tests does not count.** When a change deletes, skips, or edits an existing test, JAMNIK runs the old test against the new code; if it fails, the change is refuted or held for you. Rules you declare in `jamnik.toml` (protected paths, import boundaries, size limits, paths that need your approval) are checked by code on every change, and the agent cannot edit them for its own run.
- **Your tree stays yours.** Every run says which version of the code it works on. A change is made on its own branch in its own worktree, starting from your files as they are. You read the verdict and the diff, then take the change as uncommitted edits or drop it.
- **Repository commands run under your control.** Nothing runs until you trust the repository. On macOS, checks run in a sandbox with no network and no access to your credentials; where no sandbox exists, JAMNIK says so.
- **The agent is kept away from your secrets, as far as its CLI allows.** Codex runs under an operating system sandbox that JAMNIK tests first: no `.env`, no keys, nothing else in your home directory. Claude Code has only its own permission rules for this, and JAMNIK says so. A secret in an ordinary file stays readable to both ([details](docs/SECURITY-MODEL.md)).
- **Runs survive interruptions.** Every phase is checkpointed; an interrupted run resumes where it stopped.
- **Same task, either agent.** The spec, project memory, and evidence are agent-neutral. Facts that stop matching the repository are kept from the agent.
- **You see the cost, and why.** Each run splits its tokens into new input, input read again from the cache, and output, names what made it large, and stops at its own budget, which JAMNIK proposes with its reasons and you can change. Usage says which runs stood out and why. `jamnik runs stats` shows what the checks caught and what you kept. No account, no server, no telemetry.

What is not proven yet: that agents finish more tasks correctly with JAMNIK. On the benchmark tasks so far, every setup passed, so there was nothing to catch. The [validation plan](docs/VALIDATION.md) tests this on harder tasks and publishes the result either way.

## How it works

| Step | What happens |
| --- | --- |
| 1. Describe | "Discounts over 100% must be rejected with a clear error. Don't touch the tests." |
| 2. Compile | JAMNIK ranks the files that matter, collects facts with their sources, and writes acceptance criteria. "Don't touch the tests" becomes a scope check on the diff. |
| 3. Run | Claude Code or Codex works in `jamnik/run-<id>`, a fresh git worktree. Failing checks go back to the same agent session, within a round and token budget. |
| 4. Verify | Each criterion and each Definition-of-Done check gets a verdict with the command, exit code, and output that decided it. |
| 5. Deliver | Read the diff. Take it into your checkout as uncommitted edits, or drop the worktree. |

## Install

### Core and command line (macOS, Linux)

You need [uv](https://docs.astral.sh/uv/), git, and at least one agent CLI, [Claude Code](https://docs.anthropic.com/en/docs/claude-code) (`claude`) or [Codex](https://github.com/openai/codex) (`codex`), signed in.

```sh
uv tool install git+https://github.com/michalkonwiak/jamnik
jamnik doctor        # run inside a repository: checks git, agent CLIs, test commands
```

### Desktop app (macOS on Apple Silicon)

No signed build is published yet. Build it from source; it needs uv, Node 22.12 or newer, pnpm, Rust, and `zstd` (`brew install zstd`).

```sh
git clone https://github.com/michalkonwiak/jamnik && cd jamnik
uv run python scripts/bundle_core.py      # Python and Core for the app, in build/core/
cd desktop && pnpm install
pnpm tauri build --config src-tauri/tauri.bundle-core.conf.json
# the app is in src-tauri/target/release/bundle/macos/
```

This app carries its own Core, so it needs no separate install. It talks to Core over a local pipe and opens no network port. To use the same Core from a terminal, copy the command that the setup check in Project, Setup shows under **jamnik command**, or link the launcher yourself: `ln -sf /Applications/JAMNIK.app/Contents/Resources/core/python/bin/jamnik ~/.local/bin/jamnik`. A plain `pnpm tauri build` makes a smaller app that runs the `jamnik` installed above. See [docs/DISTRIBUTION.md](docs/DISTRIBUTION.md).

Open a repository and choose **Example task** to try local planning. Press **⌘Enter** to ask or to compile. Review the plan and the repository commands before you start an agent.

Open **Settings** with **⌘,** to choose System, Light, or Dark, adjust text and motion, choose models, or set run defaults. **⌘K** opens the command menu and searches every run.

After a run, stay in the app: **⌘2** reviews and commits the change and pushes it when you confirm, **⌘3** works on pull requests through your `gh` sign-in, **⌘4** shows what the runs cost, and **⌘5** holds the project's memory, permissions, and setup.

<p align="center">
  <a href="assets/screenshots/working.png?v=5"><img alt="A run in progress: the dachshund digs at the Agent phase while the agent works in its own copy" src="assets/screenshots/working.png?v=5" width="48%"></a>
  <a href="assets/screenshots/run.png?v=5"><img alt="A finished run: its phases, the verdict, and what each check confirmed" src="assets/screenshots/run.png?v=5" width="48%"></a>
  <a href="assets/screenshots/answer.png?v=5"><img alt="An answered question: the answer first, a follow-up field below it, and the run's tokens split into parts beside it" src="assets/screenshots/answer.png?v=5" width="97%"></a>
  <a href="assets/screenshots/pull.png?v=5"><img alt="Pull request view: what blocks the merge, and a review conversation with a button to prepare a fix" src="assets/screenshots/pull.png?v=5" width="97%"></a>
</p>

## Quick start from the terminal

```sh
cd your-repository
jamnik compile "rabaty się źle liczą przy 33%, popraw"         # print the spec; offline, no model call
jamnik ask "where is the discount rounded?"                     # one agent turn, nothing changed
jamnik run --headless -a codex "reject discounts over 100%"    # compile, run, verify in a worktree
jamnik runs                                                    # what ran, and how it ended
jamnik runs take 1                                             # apply run 1 to your checkout
jamnik runs stats                                              # what the checks caught, what it cost
```

The [command-line reference](docs/CLI.md) covers the Claude Code hook, the MCP server, memory, and every flag.

## What has been checked

JAMNIK reports evidence, so this README does too. Details and dates are in [docs/STATE.md](docs/STATE.md).

| Part | Status |
| --- | --- |
| Offline compile | Tested; measured on 12 labeled requests and 25 benchmark tasks (in-sample, see [TESTING](docs/TESTING.md)) |
| Headless runs | Tested against fake agent CLIs; one real session each on Codex and Claude Code passed, including resume and review |
| Questions, plans, reviews, and run budgets | Tested against fake agent CLIs; one real question through Codex ([record](evals/results/ask-real-codex-20261222.json)); the token accounting also on one recorded Claude Code session ([token audit](docs/TOKEN-AUDIT.md)) |
| Keeping Codex away from secrets, and changes that go on from an answer | Tested with the real Codex CLI and a scripted model in place of the provider's; not yet in a real change |
| Value against the agent alone | Not shown yet: every benchmark arm passed the fixture tasks ([outcome benchmark](docs/OUTCOME-BENCHMARK.md), [validation plan](docs/VALIDATION.md)) |
| Verification | Tested; runs only commands the repository defines, without a shell |
| Desktop app | Pre-release. Core protocol tested end to end with a fake agent; the app's screens have been checked in the running app, the full flow with a real agent not yet. Pull requests are tested against a fake `gh`, pushes against a remote on disk |
| MCP server | Tested with the MCP Python SDK client; registration in each client not yet tested |
| Windows | Not supported yet |

## Your accounts, your data

JAMNIK runs the agent CLIs you installed, as published, with the sign-in you set up in them. It never sees your credentials, has no server, and sends no telemetry. Runs count against your own Claude or OpenAI plan, under your own agreement with that provider, and JAMNIK stops a run when the provider reports a limit instead of retrying. [Privacy](docs/PRIVACY.md) lists what is stored locally and how to delete it. [Provider compliance](docs/PROVIDER-COMPLIANCE.md) records which provider terms apply, how the code enforces them, and which questions are still open.

## Documentation

[Product](docs/PRODUCT.md) · [Validation](docs/VALIDATION.md) · [Roadmap](docs/ROADMAP.md) · [Architecture](docs/ARCHITECTURE.md) · [Contracts](docs/CONTRACTS.md) · [Command line](docs/CLI.md) · [Design system](docs/DESIGN.md) · [Testing](docs/TESTING.md) · [Token audit](docs/TOKEN-AUDIT.md) · [Glossary](docs/GLOSSARY.md) · [Privacy](docs/PRIVACY.md) · [Security model](docs/SECURITY-MODEL.md) · [What each agent can do](docs/PROVIDERS.md) · [Provider compliance](docs/PROVIDER-COMPLIANCE.md) · [EU regulatory review](docs/legal/EU-REGULATORY-REVIEW.md) · [Decisions](docs/adr/)

## Contributing

Issues and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains the setup, the checks every change must pass, and how decisions are recorded. Please report security issues privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © Michał Konwiak. Mona Sans and Martian Mono, bundled with the desktop app, are under the SIL Open Font License 1.1 ([Mona Sans](desktop/src/fonts/OFL-MonaSans.txt), [Martian Mono](desktop/src/fonts/OFL-MartianMono.txt)). The app's third-party licenses are in [THIRD-PARTY-NOTICES.md](desktop/THIRD-PARTY-NOTICES.md).

JAMNIK is an independent project. It is not affiliated with, endorsed by, or sponsored by Anthropic or OpenAI. Claude and Claude Code are trademarks of Anthropic. OpenAI and Codex are trademarks of OpenAI.
