# Changelog

All notable changes to JAMNIK are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). Until 1.0, minor versions may change the CLI and the Core protocol; the protocol carries its own version (`PROTOCOL` in `src/jamnik/runtime.py`).

## [Unreleased]

### Added

- A terminal in the app (`⌘J`), in your checkout or in the copy a run works on. It is your own shell: no agent and no part of JAMNIK Core can use it (ADR 0038).
- Project, Tools lists your skills, instruction files, and MCP servers by name, and says who reads them. You can let a project's runs use your own MCP servers and CLI settings, with what that gives up said first.
- Choose how much JAMNIK does: Direct sends your words and stops, Enhance adds where to look and runs the checks, Spec writes a specification first, Autopilot also fixes and reviews. The app starts at Enhance; `jamnik run --as` in the CLI (ADR 0037).
- A change is a conversation: say what to do next under it, before or after taking it. Run the checks when you want them, and have what they found fixed with one more turn.
- Type `@` for a file and `$` for a skill, your own Codex skills included. Paste, drop, or pick pictures to send them to Codex.
- Open a file in your editor from a diff, from Changes, and from the files an answer names, at the right line. JAMNIK finds the editors that are installed; Settings, Appearance picks one (`editor.*`, protocol 2.2).
- Discard a file's unstaged changes in Changes. JAMNIK keeps what it took away in `refs/jamnik/discarded` and puts it back on request, unless the file has newer work.
- A running task shows how long it has been working. The window opens where and as large as it was.
- In the app: a menu for the code a run works on, the proposed budget with its reasons and your own limits, what the agent can read, a list of what it did with sizes, its messages while it works, the kind of a follow-up, and "Make these changes" that goes on from the answer's conversation.
- `jamnik usage` and Usage in the app say what stands out: costly runs, tokens without a result, fix turns that got nowhere, content read more than once, the largest outputs, the cache, and JAMNIK's own calls. Rules over the record, each with the runs it rests on (ADR 0036).
- A change starts from your files as they are, uncommitted work included, and every run says which code it works on. `--at <branch or commit>` works on another version. Files that look like secrets stay out of the copy and are named (ADR 0032).
- Budgets proposed per run, with their reasons: from the task and the project at first, then from the runs recorded there. New limits for the cost and the size of the conversation, your own ceilings with `jamnik limits`, and a plain statement of what each agent CLI can hold to (ADR 0034).
- `jamnik run --from-run <id>` carries out an answer. With Codex the change goes on from the same conversation instead of exploring again. A follow-up can change the mode (`runs reply --mode`), and a first turn that was cut off goes on in its session (ADR 0035).
- Agent guard (ADR 0031): Codex runs under a permission profile in the operating system's sandbox, which keeps files named like secrets, the rest of your home directory, and the network away from its commands. JAMNIK tests it before the first session and starts nothing when it does not hold. Claude Code gets its own permission rules for the same files. `jamnik doctor` and the app say which of the two applies. `JAMNIK_AGENT_GUARD=off` switches it off.
- Modes (ADR 0029): JAMNIK reads from a request whether you want an answer, an investigation, a plan, a review, a change, or only the checks, and does no more than that. You can choose another. Questions run in your checkout, change nothing, and end as `answered`; follow up with `jamnik runs reply` or in the app. New: `jamnik ask`, `--mode`, `autopilot`. Protocol 1.7 adds `route` and `runs.reply`.
- Usage of a run (ADR 0030): new input, input read again from the cache, and output that add up to the total; the largest context; the number of model calls; what made the run large; and JAMNIK's own budget, kept apart from plan limits. Claude Code turns stop at the budget in the middle, and a stopped run can go on.
- [Token audit](docs/TOKEN-AUDIT.md) of a real question that cost 686k tokens.
- Redesigned desktop app (ADR 0028): the header follows a change from Work to Changes to Pull requests; Changes and Pull requests show a list and its detail side by side; views keep their state; a notice leads to a run that ended out of sight; context menus; arrow keys in lists; new type, icons, motion, and separately designed light and dark themes. `⌘1` now opens Work, and the other views moved to `⌘2` to `⌘5`.
- New dachshund: a redrawn head, a cobalt app icon, and animated README headers. In the app it digs while an agent writes, sniffs while checks run, brings a bone for a verified run, sleeps when there is nothing to do, and can be petted.
- Project view in the app (`⌘5`): the facts JAMNIK remembers, with the reason a fact went out of date, add, confirm, forget, and undo; what may run in the repository; the setup checks; and removing a project from the list.
- Search over every run in every project in the command menu, a sign in the project list for runs that work or wait for you, and a Dock bounce when a run ends while another app is in front. Protocol 1.6 adds `runs.open`, `runs.search`, and `memory.add`, `repin`, `events`, and `revert`.
- Pull requests view in the app (`⌘3`): list, create with a description proposed from what JAMNIK verified, conversation, changes, CI, what blocks the merge, replies, fixes as task drafts, and a model review on request. Uses your `gh` sign-in. Protocol 1.5 adds `pulls.*` (ADR 0027).
- Changes view in the app (`⌘2`): the checkout's diff, staging by file or part, commits with a message proposed from the run, history, branches, fetch, fast-forward pull, and a confirmed push. Protocol 1.4 adds `git.*` (ADR 0026).
- Usage view in the app (`⌘4`): tokens, time, and the CLI's cost estimate by day, week, or month, split between the agent and JAMNIK, by model, project, setup, and task, with tokens per taken change, the plan limits Codex reports, and CSV or JSON export.
- Provider, model, and effort for each role (compile, implement, review), chosen per task, per project, or globally: `jamnik models`, `jamnik config`, `jamnik run --effort`, and the model picker and Settings, Models in the app. Models come from the installed CLIs, not from a list in JAMNIK (ADR 0025).
- A ledger of every model call with role, requested and reported model, input, cached, output, and reasoning tokens, time, and the CLI's cost estimate. `jamnik usage` reports it. Protocol 1.3 adds `providers.list`, `settings.*`, and `usage.*`.

- Desktop app for macOS (Tauri and React): projects, setup checks, offline compile with the spec and agent prompt, headless runs with live phases, verdicts, the diff, failure explanations with Retry, and cancel, resume, take, and drop. Command menu (`⌘K`), light and dark themes.
- `jamnik serve`: the Core protocol, JSON-RPC 2.0 over stdio, with generated TypeScript types (`--typescript`) and JSON Schema (`--schema`).
- Protocol methods `runs.resume` and `runs.diff`; runs report `failure` (limit, auth, missing, timeout, other) and `intent`.
- `jamnik --version`.
- Brand: the dachshund-check mark, wordmark, app icon, and generator (`assets/brand/build.py`).
- Provider and legal compliance audit (`docs/PROVIDER-COMPLIANCE.md`), privacy notice (`docs/PRIVACY.md`), and ADRs 0012 to 0014.
- `tests/test_provider_compliance.py`: shipped code never touches provider credential stores, auth settings, or sandbox-bypass modes; agent CLIs get the user's environment unchanged; nothing opens a network connection.
- License gate and third-party notices (`scripts/third_party.py`), run in CI. The app bundle includes `THIRD-PARTY-NOTICES.md` and `LICENSE`.
- Open-source project files: contributing guide, code of conduct, issue and pull request templates, security disclosure process, release workflow.

- Workspace trust (`jamnik trust`, `trust.*` protocol methods, the desktop trust card): JAMNIK runs no check command and starts no agent in a repository the user has not trusted, or whose check commands or agent configuration changed since. Inside a run, only trusted check commands run, and a run stops if the agent writes agent configuration into its worktree (ADR 0015, `docs/SECURITY-MODEL.md`).
- `docs/legal/`: EU regulatory review of the AI Act (with the Digital Omnibus) and the Cyber Resilience Act against the Official Journal and the Commission's guidelines, draft questions for Anthropic and OpenAI, and a preliminary name-availability check. No claim of compliance.
- `providers.launch`: provider CLIs start only through it, and it refuses flags that bypass permissions, sandboxes, hook trust, or settings sources.
- Claude Code agents get deny rules for edits to `.claude/`, `.codex/`, `.mcp.json`, and `.git/`.
- `jamnik doctor` reports workspace trust, and for each agent CLI whether it is signed in and whether it lists every flag JAMNIK passes (`capabilities.probe`, from the CLI's own `--help` and sign-in status commands; ADR 0016).
- Failure kind `unsupported`: the agent CLI rejected an option JAMNIK passes.
- Check sandbox on macOS (ADR 0017): repository check commands run under a Seatbelt profile with no network except localhost, writes only inside the checked tree, its own temporary directory, and package-manager caches, no reads of credential locations, and no app launching. `JAMNIK_CHECK_SANDBOX` (`auto`, `require`, `off`); evidence records `sandbox`; `jamnik verify` and `jamnik doctor` report it.
- Stale knowledge: a memory goes stale when a file, command, or identifier it named disappears, not only when its pinned file changes; `jamnik memory list` gives the reason. `jamnik doctor` reports stale memories and agent docs that name files or commands the repository no longer has.
- Test selection (ADR 0018): on a slow suite, `verify` runs the tests that depend on the change first and refutes at once when they fail; a pass still needs the full suite. No selection when the scope cannot be bounded.
- Check sandbox review: checks can no longer read the clipboard, the keychain, or the home directory beyond toolchains and caches; they get no stdin or terminal; their whole process group is killed when they end; secret values are masked in their output; a run refuses to commit or take a tree that differs from the one it verified (`verified_tree`). Every place that reports an unconfined check says it ran without a sandbox.
- `jamnik runs stats`: what the repository's checks caught in recent runs (fixed by a later turn, or stopped), what you took and dropped, verified results you dropped, and the tokens and time. Local data only.
- Benchmark arms `jamnik-loop` (the full headless loop) and `raw-retry` (one more turn without evidence, the control for extra turns), and the trust-in-done metrics `silent_failures` and `done_precision` in `evals.bench report` (ADR 0020, `docs/VALIDATION.md`).
- Project rules in `jamnik.toml` (ADR 0021): protected paths, paths that need your approval, import boundaries, change-size limits, and required quality gates, checked by code on every agent change. `Tests-intact` is on by default: a change that removes an existing test or newly skips one is refuted unless you asked for it. `jamnik.toml` is covered by workspace trust, and `jamnik doctor` shows the rules in force.
- A headless run stops instead of spending another fix turn when the last turn changed nothing or left the same checks failing with the same output.
- Benchmark: a `warehouse` fixture with diagnostic and held-out tasks, plausible wrong solutions checked by `evals.bench decoys` (no model calls), holdout splits that run only when named, and the cost of a correct result in `evals.bench report` (`docs/VALIDATION.md`).
- `Tests-intact` judges a removed or skipped test by running the old test file against the new code: a test replaced by a stronger one is no longer refuted, and an edited assertion that hides a behavior change waits for you (`Tests-edited`, ADR 0022).
- The high-risk review reads the full text of the business rules the spec cites, from your repository rather than the agent's worktree. Its findings are shown to you as possible problems instead of going back to the agent, which could otherwise "fix" correct code over a false alarm.
- `jamnik verify`, headless run reports, and the desktop run view show one change report: advice (take, read, hold), what changed in behavior by the tests (added, changed, removed, untested), and every finding with what it rests on (a check, git, a model's opinion), its limits, and what to do. A model's finding is never shown as confirmed. Protocol 1.2.
- Headless runs no longer run every check before the agent starts: only a check that fails afterwards runs at the base commit, to tell an old failure from a new one. On JAMNIK this saves about 97 s per passing run.
- Verification levels: `jamnik verify --fast` and `jamnik run --level fast|standard|deep`. Fast runs only the tests that depend on the change and always says the full suite did not run; deep adds the model review. High-risk tasks get deep by default.
- A failing check in the change report shows the end of its output, in the CLI and the desktop.
- `jamnik --help` says what JAMNIK does and which three commands to run first.
- Requests that ask to build something ("dodaj review …") are no longer read as a read-only review.
- Benchmark: `evals.bench replay` and `evals.bench review`, and 20 representative tasks from real repositories selected by a fixed rule (`evals/real/`), and a harness that prepares and grades them (`evals.real.harness`, `evals.bench run --source real`).
- The macOS app carries its own Python and Core (ADR 0019, `scripts/bundle_core.py`): it needs no separate install. Its notices cover the Python runtime and every library linked into it. `jamnik doctor` reports when `jamnik` is not on `PATH` and prints the command that links the app's launcher. The release workflow can run by hand to build the artifacts without a tag.

### Changed

- Without a choice of yours, JAMNIK starts with the agent CLI that is signed in, not with Claude Code because it is installed.
- A change that the checks refuted can be taken after a warning.
- Codex may read your skill folders (`~/.codex/skills`, `~/.agents/skills`), except files named like secrets (ADR 0037).
- Core protocol 2.0: `tree.preview` and `budget.propose` replace `uncommitted` in `compile` and `budgets` in `initialize`. An app and a Core from different sides of this change say so instead of working together.
- Remembered facts belong to a repository and are shared by its worktrees.
- Prompts point at the functions that match a request, with line ranges, instead of the first symbols of each file (ADR 0033). On 20 real pull requests the list names 81% of the files the fix changed, up from 48%, in about half the tokens. Measured without a model.
- Codex runs without subagents, as Claude Code already did. `--user-tools` brings them back.
- A change run in which the agent changes nothing ends as `no_change`, without checks, and leaves no worktree. It was `inconclusive`. Its exit code stays 1.
- Take changes appears, and works, only when a run has a change.
- A run's page opens with its result: the answer to a question, or what the agent says it did, then the evidence and the changes. Agent replies are rendered from Markdown.
- Shorter specs: repository facts appear only where a requirement cites them, and words such as "this" and "what" no longer match files. The Claude Code hook adds nothing to questions, reviews, and plans.
- The token budget of a run follows its mode, 600k for a question to 4M for autopilot. It was 2M for everything.
- Headless Claude Code gets only the built-in tools a run needs, so it cannot start subagents. `--user-tools` turns that off.
- The Core protocol is version 1.1. Runs report the failure kind `untrusted`. The CLI exits 3 when workspace trust refuses.
- JAMNIK's git commands run with git hooks, fsmonitor, external diff drivers, and textconv turned off.
- Repository check commands run without provider credential variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `CODEX_API_KEY`, and others).
- The Core runs one agent run at a time; `runs.start` and `runs.resume` are refused while a run is working.
- The local store is readable only by its owner (directory `0700`, database `0600`).
- Claude Code's `rate_limit` and `authentication_failed` errors are classified as limit and sign-in failures.
- The desktop app and README state that JAMNIK is independent of Anthropic and OpenAI.
- A missing agent CLI now fails a run with an explanation instead of crashing the run's process.
- `jamnik doctor` shows paths under your home directory as `~/...`.
- The command-line reference moved from the README to `docs/CLI.md`.
- A headless run no longer tells the agent to ask the user first when the spec has open questions; nobody can answer during the run. The agent settles each with the reading that changes the least and names its choice in the reply.
- The product is described as verified delegation; the compiler serves verification, and model compile and the hook are opt-in experiments (ADR 0020, `docs/PRODUCT.md`).
- Core's resumed-run process starts Python isolated (`-I`), so `PYTHONPATH` and user site-packages cannot change it.

### Fixed

- When Codex's launcher fails, JAMNIK shows the error it printed, not the Node.js version after it.
- With `diff.mnemonicPrefix`, `diff.noprefix`, or `color.ui=always` in your git settings, a run's diff showed raw headers instead of file names.
- With newer Codex models, the list of what an agent did held an empty entry after each command.
- A Codex program in `~/bin` or `~/.local/bin` made the folder above it readable to the agent. Only the program itself is allowed now.
- The last thing an agent said or did before a quiet stretch was not shown until it did something else.
- A question without a question mark at its end was run as a feature.
- The agent's reply was cut to its last 1,500 characters.
- A run failed to start when a branch with its name was left from another JAMNIK home.
- Follow-ups and fix turns with Codex counted the tokens of the earlier turns again. Totals recorded before this for such runs are too high.
- The cost of a resumed Claude Code session was counted again in every fix turn, because the CLI reports the whole session. Each turn now counts only its own share.
- Cancel did nothing when JAMNIK Core was started by a process that ignores SIGINT, such as a shell's background job. The run kept working.
- `AGENTS.md`, the instructions for agents working on JAMNIK, had been replaced by a self-reference; it is restored and current.
- A run no longer ends `verified` when one of the repository's checks could not decide (timed out or blocked by the sandbox); it ends `inconclusive` and says which check.
- On a Mac without xcrun's cache, a failing `make` check was read as a sandbox denial, because Apple's shims print `Operation not permitted` when they cannot write that cache. The message is now ignored and the check is refuted. The cache write stays denied.
- `jamnik doctor` no longer reports agent docs for naming a file by its basename or relative to a subpackage, a script defined in a subpackage's `package.json`, or an npm built-in command, and reports a symlinked `CLAUDE.md` once.

## 0.1.0 (unreleased)

The first version: the grounded task compiler (offline by default, Claude Code or Codex optional), `verify` with confirmed, refuted, and inconclusive verdicts, headless runs in git worktrees with fix rounds, review, budgets, checkpoints, and resume, the Claude Code hook, the MCP server, memory with audit and revert, and `jamnik doctor`.
