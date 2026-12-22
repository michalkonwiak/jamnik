# State

Start a session here. Update this file after each finished stage. Rules for model calls: [RESOURCE-POLICY.md](RESOURCE-POLICY.md).

## Where things stand (2026-12-22)

- **M0, prompt compiler: done.** `jamnik compile`, `run`, `log`, `install`, and the Claude Code hook. `TaskSpec` IR with grounding diagnostics J000 to J008.
- **Business context: done.** Doc sections (`docs/*.md`, ADRs, README) reach the compiler as citable facts `D1`, `D2`, .... Numbers in a doc-backed rule must come from the cited section. Fact citations may carry their source (`F5 (AGENTS.md)`).
- **M1, outcome benchmark: tooling done, full run deferred.** `evals/bench.py` runs 5 arms (raw, jamnik, jamnik-offline, pstack, jamnik+pstack) on 25 validated tasks in 5 fixture repos. Partial results are in [OUTCOME-BENCHMARK.md](OUTCOME-BENCHMARK.md). The full run waits for the maintainer's approval and call budget.
- **Resource policy: in force.** `evals/quota.py` gates model-backed evals on `JAMNIK_LLM_BUDGET` and refuses more than one worker.
- **M2, verification and evidence: done, one model check pending.**
  - `jamnik verify` runs the repository's own Definition of Done commands and known criterion commands, gives each check a confirmed, refuted, or inconclusive verdict, and stores an evidence bundle (`src/jamnik/verify.py`).
  - `jamnik mcp` serves `compile` (offline by default) and `verify` over stdio (`src/jamnik/mcp_server.py`).
  - Compile cost: the Codex compile no longer loads the user's plugins and MCP servers, and the repository map summarizes large trees by directory. Offline, `evals/prompt_size.py` shows the compile prompt on this repository at 7.2k estimated tokens, down from 8.2k. Fixture prompts are unchanged.
  - Fixed: `git status` parsing cut the first changed path (`.gitignore` became `gitignore`).
- **Token overhead (ADR 0007): addressed offline, model check pending.**
  - Compile is offline by default (CLI, hook, MCP). A model compile is opt-in with `-b` or the `jj ` hook prefix.
  - The offline spec cites up to 3 matching doc sections by heading and line without copying them.
  - The Definition of Done asks for one combined check command and a short report, and tells the agent the checks are re-run. Medium risk no longer asks for a review.
  - The benchmark has a `jamnik-offline` arm for the next approved run.
- **Offline context selection: improved, verified offline only.**
  - `Repo.search` widens Polish requests with `repo.GLOSSARY` (Polish stems to English identifier words, verb prefixes stripped) and ranks files that contain an exact identifier from the request first.
  - `evals/context_eval.py` (free) scores file recall against the benchmark's reference solutions. All 25 tasks: 0.567 before, 0.88 after; holdout 0.611 to 1.0; v2 0.45 to 0.70. In-sample: the rules were added after reading misses from every split.
  - Compiler eval offline: kind accuracy 0.778 to 1.0, file recall 0.60 to 1.0, spec 285 to 315 estimated tokens (`evals/results/compiler-offline-20261221-search.json`). Those 12 cases were the tuning set.
  - The model-backed compiler eval that AGENTS.md asks for after a `repo.search` change is deferred: no model calls for evals until the maintainer approves a budget.

- **Approved model checks (2026-12-21): done, 6 of 6 calls used.** The maintainer approved at most 6 sequential calls, no repeats, no full benchmark.
  - Compiler eval after the `repo.search` change, Codex, `--cases vat,free-shipping` (2 calls, `evals/results/compiler-codex-6.2-sol-medium-20261221-search.json`): kind 1.0, file recall 1.0, question precision 1.0, recall 1.0 on both, the same as the earlier run (`compiler-codex-6.2-sol-medium-after.json`). Spec tokens 734 and 712 against 681 to 696 and 588 to 742 before: free-shipping is 38 above its earlier maximum, one observation.
  - Compile cost of `7df40fe` (2 calls, `evals/compile_cost.py`): 19,420 to 16,842 input tokens (13% fewer); 14.0 s to 16.8 s, one observation each, so no time claim.
  - Real headless runs (2 calls, `evals/results/headless-real-20261221.json`): Codex `gpt-6.2-sol` and Claude Code `sonnet` each verified the discount-rounding bugfix in one turn; the hidden test passes on both diffs. Codex 140,810 tokens, 30 s; Claude 154,948 tokens, $0.19, 17 s.
  - The Codex run found a real bug: with no git identity, the finish phase crashed after the checks had passed. Fixed in `b6f35c6`: the work stays staged and the run reports why.
- **Second approved check (2026-12-21): done, 6 of 6 calls used.** Session resume and high-risk review on real CLIs (`evals/results/headless-real-resume-review-20261221.json`, ADR 0010).
  - Resume works on both CLIs: each fix turn continued the same session (checked in the CLIs' own session logs). Codex correctly refused to edit a test outside the stated scope (refuted); Claude rewrote that test and JAMNIK reported verified.
  - The high-risk run stalled: the spec said "stop for approval", nobody approves in a headless run, and the review then ran on an empty diff.
  - Fixed without model calls: unattended workflow for headless runs, no review of an empty diff, reviewer uses the agent's model, `RunState.message` kept apart from `note`, and a `Scope` criterion that refutes edits outside paths the request names. Re-verifying Claude's real worktree now refutes `Scope`.
- **M6 desktop, step 1: Core protocol done, verified with deterministic tests.** `jamnik serve` (JSON-RPC 2.0 over stdio, `src/jamnik/runtime.py`, ADR 0011): 16 methods, `run.event` notifications, runs in child processes, cancel by SIGINT with the checkpoint kept, generated TypeScript in `desktop/src/core/protocol.ts`. `tests/test_runtime.py` runs a real child-process run and a cancel against the fake agent CLI.
- **M6 desktop, steps 2 to 4: built; partly verified in the running app.** `desktop/` holds a Tauri 2 shell (`src-tauri/src/lib.rs`: finds and supervises `jamnik serve`, allow-listed calls, restarts with backoff, detects a Core too old to serve) and a React 19 UI with resizable panels (`docs/DESIGN.md`): welcome, Core install and update gates, projects, readiness from `doctor`, compile with spec and agent prompt, start, a run view with a phase trace, evidence, the diff, failure explanations with Retry, and cancel, resume, take, drop. Command menu (`⌘K`), Settings (`⌘,`) with system, light and dark themes, reading and motion preferences, run defaults, shortcuts and diagnostics. The desktop includes a first-task guide, per-project drafts in memory, run filtering, a responsive inspector and confirmations for take and drop.
  - Core additions for the app: `runs.resume`, `runs.diff` (read-only, secret-filtered), `ready` and `answers` on `compile`, `failure` and `intent` on runs, `home` on `initialize`, `jamnik --version`, `~` paths in `doctor`. A missing agent CLI now fails a run instead of crashing its process.
  - Native macOS checks covered the editor, compilation, prompt selection, navigation, full screen, and the command menu. The [desktop regression suite](AGENTIC-SDLC.md) uses Chrome, Core, a temporary Git repository, and a scripted agent. Live provider runs and the full native interruption and recovery flow remain unverified.
  - The dachshund, uppercase wordmark, app icon, engineer illustration, README headers, social preview, and the poses in the app share [one artwork generator](../assets/brand/build.py).
  - Open-source files: README rewritten around a real screenshot, `docs/CLI.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1), issue and pull request templates, `CHANGELOG.md`, `docs/DISTRIBUTION.md`, a tag-driven release workflow that drafts a release with checksums (not run yet; signing only with the maintainer's Apple secrets).
- **Provider and legal compliance audit: done; code safeguards verified with deterministic tests (2026-12-21).** `docs/PROVIDER-COMPLIANCE.md` (26 findings, each marked law, terms, security, or needs interpretation, with official sources and the date checked), `docs/PRIVACY.md`, ADRs 0012 (provider access boundary), 0013 (dependency licenses and notices), and 0014 (local data and regulatory position). No claim of legal compliance: the open questions are listed with owners.
  - Enforced in code: `src/jamnik/providers.py` (agent CLIs get the user's environment unchanged; repository checks run without provider credential variables), one agent run at a time in the Core, store permissions `0700`/`0600`, Claude Code `rate_limit` and `authentication_failed` classified, "independent of Anthropic and OpenAI" in the app and README.
  - Tests: `tests/test_provider_compliance.py` (no credential stores, auth settings, or sandbox-bypass modes in shipped Python, TypeScript, or Rust; recorded CLI invocations keep credentials untouched; checks see no credentials, confirmed by a mutation; no network code; store permissions), `tests/test_runtime.py` (one run at a time; one agent call after a limit), `tests/test_third_party.py`.
  - Licenses: `scripts/third_party.py` gates 35 Python, 232 Rust, and 31 npm packages against the ADR 0013 allow list (all permissive, 5 MPL-2.0 crates, two OFL fonts), writes `desktop/THIRD-PARTY-NOTICES.md`, which the app bundle includes; CI runs both gates.
  - Open, for the maintainer with counsel before any paid offering: provider confirmation for automated use on consumer plans (P-04, P-14, P-18), copyright of AI-assisted code (P-17), trademark search for "JAMNIK" (P-21), AI Act Art. 50 (P-23), CRA duties if monetised (P-24).
- **Workspace trust and security boundaries: done, verified with deterministic tests only (2026-12-21).** ADR 0015, `docs/SECURITY-MODEL.md` (risk analysis of hooks, MCP, project configuration, environment inheritance, and verification of agent-written code).
  - `src/jamnik/trust.py`: nothing runs from an untrusted or changed repository; inside a run only trusted check commands run, and agent configuration written into a worktree fails the run. `jamnik trust`, `trust.*` protocol methods (protocol 1.1), the desktop trust card, a `doctor` finding.
  - `providers.launch` checks every provider argv at run time (any `--dangerously-*`, unsafe sandbox or permission modes, `--trust`, `--profile`, settings overrides, non-allow-listed `-c`). Git hooks, fsmonitor, external diff, and textconv are off in JAMNIK's git calls. Claude Code agents get deny rules for edits to agent and git configuration.
  - Tests: `tests/test_trust.py` (real check commands, real git hooks and fsmonitor, the fake agent planting a hook or a check target, the protocol refusing runs, launch refusals). Mutation checks caught each removed safeguard. Not verified against real CLIs: how Claude Code and Codex treat the deny rules and a worktree path; those rest on their documentation.
  - Check sandbox (2026-12-22, ADR 0017): on macOS every check runs under a Seatbelt profile (no network but localhost, writes only in the checked tree, its temporary directory, and caches; `.git`, agent configuration, and the store read-only; credential paths unreadable; no app launching). `tests/test_sandbox.py` runs real checks against each rule; removing any rule fails a test, and the test caught a rule-order bug where a cache allowance re-opened the store. JAMNIK's own ruff, pyright, and pytest pass inside it. The desktop regression suite passes with it. Linux and Windows checks still run unconfined and say so. A confined check that fails with a denial in its output is `inconclusive`, not `refuted`, so no fix turn is spent on it.
- **Distribution, checked by hand (2026-12-22):** `uv tool install` from GitHub works into an empty tool directory. The macOS app now carries its own Python and Core (ADR 0019, `scripts/bundle_core.py`, `tauri.bundle-core.conf.json`): a copy run with an empty home directory and `PATH=/usr/bin:/bin` started the bundled Core, which answered `initialize` and `doctor` and stopped with the app. `doctor` prints the `ln -s` command for the app's `jamnik` launcher. The release workflow bundles Core and can run by hand without a tag; it has not run yet. Signing the bundled libraries is untested ([DISTRIBUTION.md](DISTRIBUTION.md)).
- **Provider adapters: capability probes done, verified on fakes and once against the installed CLIs (2026-12-21).** ADR 0016. `src/jamnik/capabilities.py` compares each CLI's `--help` with the flags the adapters pass and reads sign-in state from `claude auth status` and `codex login status` (account details dropped). `jamnik doctor` reports both. Failure kind `unsupported`. Codex App Server: assessed, not adopted (experimental in CLI 0.177.4); `codex exec` stays the default.
- **Legal follow-up (2026-12-21): drafted, nothing sent.** `docs/legal/EU-REGULATORY-REVIEW.md` (AI Act, Digital Omnibus 2026/1744, CRA, Commission guidelines C(2025) 5053, C(2026) 7702, C/2026/6013, all read in the official texts), `docs/legal/PROVIDER-QUESTIONS.md` (for the maintainer to send), `docs/legal/NAME-AVAILABILITY.md` (package names free; trademark registers not searchable automatically, so not searched).
- **Hook gate (token overhead in daily use): done, verified offline.** The Claude Code hook no longer adds a spec to follow-ups ("ok, teraz uruchom testy", "what did you change?"). On 40 labeled prompts: 350 to about 220 estimated tokens per prompt, follow-up suppression 0.0 to 1.0, task recall 1.0. The holdout scored 0.8 / 0.9 once before a fix, so the final 1.0 / 1.0 is in-sample (`evals/results/hook-gate-20261221.json`).
- **M3, headless loop: built; first turn, resume, and review exercised in real sessions.** The unattended high-risk wording has not had a real run yet.
  - `jamnik run --headless` (`src/jamnik/loop.py`, `src/jamnik/agents.py`, ADR 0008): worktree on `jamnik/run-<id>`, agent turn, `verify`, fix turns in the same session on refuted checks, one fresh-context review for high-risk specs, caps on rounds, tokens, and cost, a commit to the run's branch.
  - Checkpoints in the `runs` table after every phase; `jamnik run --resume <id>`, `jamnik runs`. Spans in `$JAMNIK_HOME/traces/run-<id>.jsonl`.
  - Verified on fakes: `tests/test_loop.py` (9 tests, fake `codex` and `claude` executables) covers the fix round, round cap, token cap, resume, review, secret filtering, the no-change case, and Claude's permission flags.
  - `jamnik runs take <id>` applies a finished run's change to your tree, uncommitted, and removes its worktree and branch; `jamnik runs drop <id>` discards it. Tested on fakes (`tests/test_loop.py`) and used on the two real runs' worktrees.
  - `Scope` also covers "nie ruszaj X" / "don't touch X" and frozen tests ("nie ruszaj testów": existing test files may not change, new ones may be added). Re-verifying Claude's real worktree with that wording refutes `Scope`.
  - `jamnik doctor`: git and git identity, agent CLIs and versions, detected checks, the hook, interrupted and unclaimed runs, each with its fix. Exit 1 only when JAMNIK cannot work (no writable home, no agent CLI). Tested in `tests/test_cli.py` and run on this repository.
  - Agent isolation: headless Claude no longer loads the user's MCP servers and skills (`--strict-mcp-config --disable-slash-commands`, flags from `claude --help` 2.1.346), matching Codex's `--ignore-user-config`; `--user-tools` opts back in. The token effect is unmeasured: the real Claude runs above used 112k tokens on a first turn with them loaded. Measuring needs one approved call.
  - Adaptive fix turns: outside bugfixes, a run whose only failures were already red at baseline spends no fix turn (one measured fix turn cost 50k to 118k tokens) and ends `inconclusive` with a note. Tested on fakes.
  - Interrupted sessions: one process per run (pid lock, stale locks taken over), interrupted runs listed with their resume command, Ctrl-C exits 130 with the checkpoint kept. Tested on fakes.
  - Verified in a real session: the first-turn and resume flags of both CLIs, and the Codex review call.

- **M4, repository intelligence: started, verified offline.**
  - Test-to-code map (`Repo.imports`, `Repo.tests_for`): by file name and by import, through `index.ts` and `__init__.py` re-exports. Python and relative JS/TS imports only.
  - The offline spec lists the test of each of its top three source files (`why: tests <file>`). Spec size 315 to 321 estimated tokens in the compiler eval; file recall unchanged at 0.88 (`evals/results/context-offline-20261221-tests.json`). The benefit to the agent is an estimate: the reference solutions rarely touch tests.
  - `verify` now decides test criteria: `refuted` when no test file changed, `confirmed` when one did and the test command passes.
  - Cost on a synthetic 5,600-file repository with 1,400 test files: offline compile 0.45 to 0.49 s and 0.23 to 0.27 s for two requests (script in the session scratchpad, not committed; estimate-grade).
  - Fixed: the 6,000-file scan cap cut in path order, so on larger repositories whole directories late in the alphabet (often `tests/`) were invisible. Over the cap, code and docs now come before assets and data, and when code alone is over it every directory keeps files. On a synthetic 12,000-file repository the offline spec now lists the matching test; before, no test file was scanned.

- **M5, memory: built, verified with deterministic tests.** `src/jamnik/memory.py`, `jamnik memory` (ADR 0009). Answers become candidates; confirmation or a recurring answer promotes them; confirmed memories matching a request reach compiles as `M` facts; an append-only event log with `revert`; staleness by file hash; repository and `user` scopes; credential-like claims refused. `tests/test_memory.py` (8 tests).
  - MCP clients can suggest memories with `remember`; they stay candidates until `jamnik memory confirm` (`tests/test_mcp.py`, verified with the MCP SDK in-process, not in a real client).

- **v0.1.0 readiness (2026-12-22): in progress.** The checklist with evidence is [RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md). No tag and no release until the maintainer decides.
  - Sandbox review (`docs/SECURITY-MODEL.md`, ADR 0017 items 5 to 9): checks lost the clipboard, the keychain, home-directory reads beyond toolchains and caches, stdin and the terminal, and processes that outlive them; secret values are masked in their output; a run commits and `take` applies only the tree it verified (`verified_tree`). Every unconfined report says "WITHOUT a sandbox".
  - Test selection (ADR 0018, `src/jamnik/selection.py`): on a suite that took 30 s or more, the tests that depend on the change run first; their failure refutes, their pass still needs the full suite. Verified with a scripted pytest and mutation checks; not yet seen on a real slow suite.
  - Stale knowledge (`src/jamnik/refs.py`, ADR 0009 amendment): memories record the paths, commands, and identifiers they named and go stale when one disappears; `doctor` reports agent docs naming what the repository no longer has. Running it on JAMNIK found three false-positive patterns, now fixed (`9f9bf9f`).
  - `AGENTS.md` had been a self-reference since `0df707b`; restored in `4c339a7`.
  - CI: macOS arm64 runners never picked up the `sandbox` and `desktop` jobs ("not acquired ... after multiple attempts"). `237a6f4` moved `desktop` to Ubuntu and `sandbox` to `macos-15-intel`. All three jobs are green on `ad30da1`. The desktop suite's retry race was fixed in `18225ad`.
  - Dependency audit: pip-audit, `pnpm audit --prod`, and `cargo audit` found no known vulnerabilities.
  - The first sandbox job to reach a runner found two real bugs, both fixed: a run ended `verified` when a repository check was inconclusive (`69db759`), and on a Mac without xcrun's cache a failing `make` check looked like a sandbox denial (`ad30da1`).

- **Product review (2026-12-22): done, ADR 0020.** The product is verified delegation; the compiler serves it. Evidence: in 249 archived benchmark trials every arm passed and none reported a false done (`silent_failures` 0.0), the compiler's questions cost first passes, and model compile cost 63.6k tokens per task on Codex. The headless loop had never been benchmarked.
  - Added: the `jamnik-loop` benchmark arm with `silent_failures` and `done_precision` (tested with a fake agent only); `jamnik runs stats`; headless runs settle open questions instead of telling the agent to ask.
  - Fixed in the harness: a bare `pytest` check in a loop trial found the harness's own venv. Trials now activate the run worktree's environment.
  - Plans: [VALIDATION.md](VALIDATION.md) (hard tasks, a `raw-retry` control, budget bounds), [BETA.md](BETA.md) (closed beta, scenarios, signals), and [ROADMAP.md](ROADMAP.md) rebuilt around the validation gate.
- **Engineering layer (2026-12-22): ADR 0021, verified with fake agents and decoys only.** The six hypotheses from the maintainer were audited: policy engine, deterministic change checks, and recovery built; model-judged intent, adaptive context, adaptive execution beyond `policy.workflow`, and learning from rejected runs deferred, each with the evidence it waits for.
  - Built: project rules in `jamnik.toml` (`rules.py`: protected, approve, boundaries, size, gates) and `Tests-intact` on by default; `jamnik.toml` in the trust hash and read from the origin; `doctor` shows the rules. A fix turn that changes nothing or repeats the same failure ends the run.
  - Benchmark, free: the `warehouse` fixture with 4 diagnostic and 2 held-out tasks (all 31 tasks pass `evals.bench validate`), `run` skips holdout splits unless named, 8 decoys with `evals.bench decoys`, and `tokens_per_correct` / `seconds_per_correct` in the report. Decoys: JAMNIK refused 4 of 8, and 2 of the 6 that pass the agent's own suite, both through the new rules (`evals/results/decoys-20261222.json`).
  - Waiting for approval: pilot stage 1, `raw` on the 4 diagnostic tasks, at most 8 Codex calls (VALIDATION.md "Budget").
- **Semantic verification and real tasks (2026-12-22): ADR 0022; pilot stage 1 done (4 of 10 approved Codex calls).**
  - Stage 1: Codex alone passed all 4 diagnostic tasks, added tests each time, and once implemented an unrequested rule. Replay found one false refusal by `Tests-intact` (a replaced test). Fixed by running the old tests on the new code; `Tests-edited` holds changes that alter behavior an old test pinned. Decoys: 3 of 6 suite-passing ones held, up from 2. Replay: 0 of 4 correct changes refused.
  - Rule-grounded review: the high-risk review reads the cited doc rules from the origin repository. Measured with 7 approved Codex calls (`evals/results/review-measurement-20261222.json`): 3 of 3 wrong changes flagged for the right rule, 2 of 4 correct ones flagged, the unrequested rule missed. Its findings now go to the user, not back to the agent.
  - Change report (ADR 0023): the behavior delta (added, changed, removed, untested), an evidence basis on every finding, one report with advice for the CLI and the desktop (protocol 1.2), and runner adapters (`runners.py`; pytest parsed, vitest and jest narrowed only). Replay, no model call: the 4 correct pilot changes get `take`; none of the 8 decoys does (5 `hold`, 3 `read` only because they changed no test).
  - Adaptive verification (ADR 0024): lazy baseline (a passing run no longer runs the checks at the base; 97 s on JAMNIK, measured once with overlapping load) and levels fast, standard, deep. Parallel checks and result caching deferred with reasons.
  - Real tasks: 20 from werkzeug and click by the fixed rule (`evals/real/`, 6 holdout). babel not mined yet. `evals.bench run --source real` runs them (harness `evals/real/harness.py`, validated without model calls: 14 of 14 non-holdout tasks fail at the base and pass with the upstream fix, suite included; holdout not run).
  - Dogfooding started ([DOGFOODING.md](DOGFOODING.md)): offline compile and `verify` on JAMNIK's own change found a misclassification (fixed) and a real test failure.

- **Developer workspace (2026-12-22): built, checked on fakes.** The app covers the path from a repository to a pull request; protocol 1.6.
  - Models per role, resolved task, project, global (ADR 0025); the call ledger and Usage (`⌘4`). The model lists and plan limits were read from the real CLIs. No agent run with a chosen effort has been made.
  - Changes (`⌘2`): stage by file or part, commit, history, branches, fetch, pull, confirmed push (ADR 0026). Real git, remote on disk; no network push from the app.
  - Pull requests (`⌘3`) through the user's `gh` (ADR 0027). Fake `gh` only: `gh` is not signed in on the maintainer's machine. First real check: `gh auth login`, then open the view on this repository and compare it with GitHub. The model review of a pull request has not run in a real session.
  - Project (`⌘5`): memory, permissions, setup. Search over all runs, activity of other projects, Dock bounce at the end of a run (the bounce itself not seen in the packaged app).
  - Read from the real GitHub on 2026-12-22 through `jamnik serve` and a signed-in `gh`: state, list, details, and diff of a public pull request. Creating, commenting on, and reviewing a pull request are still checked only with a scripted `gh`.
  - Redesign (ADR 0028, `docs/DESIGN.md`): new shell, identity, themes, and motion; protocol and Core unchanged. Checked in Chrome with `qa/workspace.mjs` (three parallel parts, light and dark, 540 to 1920 px, scripted agent and `gh`), a contrast and accessible-name audit of the five views in both themes, and frame timing on the production build (no frame over 17 ms while switching views, toggling panes, typing, and opening a run).
  - Fixed on the way: `runs.cancel` did nothing when the app started Core with SIGINT ignored; an event for a project not opened yet left its run list with one run.

- **Intent and token use (2026-12-22): built, checked on fakes and on one recorded session.** A real question had cost 686k tokens and ended *Inconclusive*. [TOKEN-AUDIT.md](TOKEN-AUDIT.md) has the breakdown and the causes. No model was run for the audit or the fixes.
  - Modes (ADR 0029): `intent.route` picks one of seven from the request; questions, plans, and reviews run read-only in the checkout and end `answered`. `jamnik ask`, `jamnik runs reply`, `--mode`; protocol 1.7.
  - Usage (ADR 0030): parts that add up, largest context, causes, per-mode budgets that hold inside a Claude Code turn.
  - Checked with scripted agents: `tests/test_intent.py`, `tests/test_modes.py`, `desktop/qa/workspace.mjs`. Checked on real data: replaying the recorded session through `ClaudeStream` gives the CLI's own totals.
  - **Not checked in a real session:** any read-only run on either CLI, follow-ups, the stop in the middle of a turn, the deny rules for secret files, how `--max-budget-usd` counts in a resumed session, and whether a question now costs less.

- **Agents that work better, not only measured (2026-12-22): built.** Core protocol 2.0. One approved real question through Codex, used ([record](../evals/results/ask-real-codex-20261222.json), [TOKEN-AUDIT.md](TOKEN-AUDIT.md)); that budget is spent.
  - Agent guard (ADR 0031), checked with Codex CLI 0.179.0 and a scripted model (`tests/test_codex_contract.py`, skipped in CI). Claude Code's rules rest on its documentation.
  - Which code a run works on (ADR 0032, `tree.py`), starting points by function (ADR 0033, `locate.py`), budgets with reasons (ADR 0034, `budget.py`), one conversation from question to change (ADR 0035), usage observations (ADR 0036, `insights.py`).
  - Forking, resuming a cut turn, and the conversation limit: real Codex CLI with a scripted model. Everything else, the app included: fakes.
  - Decided against: a stored index, embeddings, and the Codex App Server for agent turns (its sign-in terms, P-09).

- **A place to work all day (2026-12-22): in progress.** Direction and backlog: [ROADMAP.md](ROADMAP.md). Core protocol 2.2.
  - Built: help levels, a conversation around a change, checks on request, `@` files, `$` skills, pictures for Codex (ADR 0037); files in the editor, discard and put back; skills, instructions, and MCP servers listed in Project, Tools, with the user's own tools as an open choice.
  - **Real, two approved Codex calls, both used:** a question and the change that went on from it, started from the built app ([record](../evals/results/ask-implement-real-codex-20261222.json)). Question: 56,366 tokens, 14 s, 2 operations. Change: 445,202 tokens, 94% of them read again from the cache, 87 s, 13 operations, no content read twice. Verdict `verified` after 241 s of checks; a test written beforehand and kept from the agent passes. The run went on while the window was closed. Taking the change in the window is still to do. One run says nothing about savings.
  - Fakes in the built app: `desktop/qa/native.py`, six parts. What each CLI can do, and how that is known: [PROVIDERS.md](PROVIDERS.md).

## What the measurements say

- Every arm passes every completed task on Sonnet and on `gpt-6.2-sol`. The fixture tasks do not separate the arms on correctness.
- On Sonnet the JAMNIK spec cut the executor's tokens (about 157k against 179k for raw). On Codex, with compile tokens counted, JAMNIK used more tokens (+63.6k per task, 95% CI 27.7k to 102k) and more time (+33.6 s) than raw.
- The compile call is the cost to cut: about 8 s on Sonnet and 16 to 17 s on Codex, plus its input tokens.
- Compiler eval on Codex, after the doc-grounding fix: kind accuracy 1.00, file recall 1.00, question precision 0.889, question recall 0.833 (`evals/results/compiler-codex-6.2-sol-medium-after.json`).

## Decisions

- Agent CLIs are the model backends (ADR 0002). The benchmark executor is Codex.
- JAMNIK never handles provider credentials or changes how a CLI signs in; one person, one machine, one account (ADR 0012). Nothing from a repository runs until the user trusts it (ADR 0015). Dependency licenses follow an allow list (ADR 0013). No telemetry; regulatory positions hold only while JAMNIK stays free and local (ADR 0014).
- Hidden tests and reference solutions live outside the agent's repository. `evals.bench validate` checks that each hidden test fails on the base repo and passes on the reference.
- An agent run that changes no file counts as a clarification, which is one intervention.

## Next tasks

0. **The backlog in [ROADMAP.md](ROADMAP.md), from the top:** the terminal needs an ADR first.
0. **Real sessions still missing:** GitHub after `gh auth login` (free), a pull request review, a picture, and anything with Claude Code in the app. Each model call needs approval.
1. **Validation:** the 7-call review measurement is done (ADR 0022). The real-task harness is done: `evals.bench run --source real` (docs/VALIDATION.md). Free next: mine babel. Stage 3 (up to 28 calls) needs an approval and does not need babel.
2. **Dogfooding:** keep using offline compile and `verify` on JAMNIK changes and log what happens in [DOGFOODING.md](DOGFOODING.md). Open items there: the trust prompt lists `ruff format`; sandboxed `verify` is about 50% slower than an unsandboxed run.
3. **v0.1.0 checklist ([RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md)):** run the release workflow by hand and install its `.dmg` on a clean account; merge the changelog sections. The real-session rows need a small model budget from the maintainer.
4. **Model checks waiting for a budget:** one high-risk headless run with the unattended workflow (about 2 calls) to confirm the agent now carries the task out; one isolated Claude headless run on `shop_discount_rounding` (1 call) to compare its tokens with the 154,948 of the non-isolated run in `evals/results/headless-real-20261221.json`. The 2026-12-21 budgets (6 + 6 calls) are spent.
5. **Client registration:** try `jamnik mcp` in Claude Code, Codex, and Cursor (the maintainer's sessions, no extra eval calls).

## Commands

```sh
uv run ruff format . && uv run ruff check . && uv run pyright && uv run pytest   # free
uv run python -m evals.compiler_eval                                              # offline, free
uv run python -m evals.bench validate                                             # free, no model
uv run python -m evals.bench report evals/results/<file>.jsonl                    # free
uv run python -m evals.prompt_size                                                # free, compile prompt size
uv run python -m evals.context_eval                                               # free, offline file recall
jamnik verify                                                                     # runs repo checks, no model
```
