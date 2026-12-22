# Roadmap

JAMNIK is first a place to work with coding agents all day, and then a place that adds specification, verification, and workflow where the user wants them ([ADR 0037](adr/0037-how-much-jamnik-does-is-the-users-choice.md)). Work goes in small slices that are each usable when they land. A basic function is added when its absence makes someone leave the app. Everything that claims to make agents better needs a measurement first ([ADR 0020](adr/0020-verified-delegation.md)). Current status in detail: [STATE.md](STATE.md).

## Built (M0 to M6)

| Milestone | What exists | How it was checked |
| --- | --- | --- |
| M0 Compiler | `TaskSpec` with grounding diagnostics, policy tables, offline and model compile, the hook | Compiler eval, 12 labeled cases |
| M1 Benchmark harness | 25 validated tasks in 5 fixture repositories; arms for raw, spec, skill set, and now the loop | Partial runs: all arms tied; model compile cost more ([OUTCOME-BENCHMARK.md](OUTCOME-BENCHMARK.md)) |
| M2 Verification | `jamnik verify`, evidence bundles, MCP `compile` and `verify` | Tests; real sessions |
| M3 Headless loop | Worktrees, checks before and after, fix turns, review, caps, checkpoints, take and drop | Fakes; 4 real sessions |
| M4 Repository intelligence | Test map, test selection for slow suites, scan limits for large trees | Tests; offline evals |
| M5 Memory | Candidates, confirmation, sources, staleness by hash and by reference, revert | Tests |
| M6 Desktop | Tauri app over the Core protocol, with Core bundled inside | Regression suite with a scripted agent; fresh-user launch |
| Workspace | Models per role, usage, changes and push, pull requests, project memory and permissions, search over all runs (ADR 0025 to 0027) | Core tests; the app's regression suite on a scripted agent, a remote on disk, and a fake `gh`. Not checked in a real agent or GitHub session |
| Security | Workspace trust, macOS check sandbox, provider boundary, license gate | Tests with mutation checks; reviewed 2026-12-22 |

## Order of work

| # | Area | State |
| --- | --- | --- |
| 1 | Working with an agent: conversation, files, pictures, diffs, editor | Built in part, see the backlog |
| 2 | Reliability in real sessions | One question and one change by Codex went through the app; Claude Code has not been tried in the app |
| 3 | Skills, MCP servers, instructions | The agent CLIs' own are used and listed. JAMNIK adds no format of its own |
| 4 | Context | Starting points by function, carried conversations, repeated reads reported. Whether they save tokens in real work is not measured |
| 5 | Stages of a workflow the user can set, skip, or approve | Four levels; no stages of one's own yet |
| 6 | Verification that finds more | Behavior delta, affected checks; benefit not measured (V below) |
| 7 | Public beta | [BETA.md](BETA.md), waits for the maintainer |

## Backlog

Each row is one reason to leave the app today. The order is by how often a day meets it.

| Slice | Why it makes someone leave | Done when |
| --- | --- | --- |
| Terminal in the app, in the checkout or in a run's copy | Starting a server, a migration, one test | A shell with colors, resize, and copy; closing it warns about a running program. Needs an ADR: it runs with the user's rights and never with the agent's |
| More than one task at a time | `runs.start` refuses a second agent (P-07), so the user waits | A second task can wait in line and starts by itself. Running at the same time is the user's choice per task, with the shared plan limit said first |
| Colored code in diffs and answers | Reading a long diff | Colors from the file's language, within the size budget of the app |
| Comments on lines of a diff, sent as one message | "Here, and here" is hard to say in words | Picked lines become quotes with paths in the next message |
| Failures compared test by test | A suite that was already red hides a new failure in it | A test that failed before and one that fails now are told apart |
| Dependencies in a run's copy | A fresh worktree has no `node_modules` | A setup command per project, trusted like a check |
| Requests saved for later use | The same review request typed every week | The CLI's own skills first; a prompt is saved as a skill in the project |
| Stages per project | Different projects need a review, an approval, or a pull request at the end | Named stages with skip, approve, and budget, kept in `jamnik.toml` |
| Merge a pull request | The last step still happens in the browser | With confirmation, only when the forge says it can be merged |
| Pictures for Claude Code | Only Codex gets them | Sent by a documented option and seen in a real session |

## V. Prove the value (needs budget)

The gate for areas 4 and 6, and for any claim that JAMNIK makes agents better. Plan: [VALIDATION.md](VALIDATION.md).

1. Build tasks with headroom (free): diagnostic tasks and decoys in the `warehouse` fixture are built; bug-fix tasks from real repositories, selected by a rule fixed in advance, are next. The `raw-retry` control arm is built.
2. Staged pilot, each stage approved separately ([VALIDATION.md](VALIDATION.md) "Budget"). Stage 1 done: no headroom on the diagnostic fixture. Next: the rule-grounded review measurement (7 calls), then stage 3 on 20 real tasks from werkzeug and click once the harness runs them.
3. Main run on representative and holdout tasks: `raw`, `raw-retry`, `jamnik-offline`, `jamnik-loop`, sized from the pilot.
4. Publish the results, negative ones included, with a cause for every JAMNIK loss. Then decide on model compile (keep or remove) and on the compiler's scope.

Exit: a holdout result for silent failures, first pass, regressions, tokens, and interventions, against `raw` and `raw-retry`.

## R. Release v0.1.0

1. Run the release workflow by hand and install its `.dmg` on a clean account.
2. Closed beta ([BETA.md](BETA.md)), two weeks.
3. Close or document every row of the [release checklist](RELEASE-CHECKLIST.md).
4. The maintainer tags and publishes. Agents never do.

## After V, only where the evidence points

| Candidate | Starts when |
| --- | --- |
| Retry a run with the other agent | The beta or the benchmark shows runs that one agent fails and the other might pass |
| Learning from refuted checks: recurring failures become memory candidates | Testers repeat the same fix turn across tasks |
| Signed, notarized build and an update channel | The maintainer has a Developer ID; before a public download |
| GitLab pull requests: a second `Forge` | A user with a GitLab repository asks |
| Linux check sandbox | Linux users ask for headless runs |
| Graph-based context ranking or tree-sitter | The large-repository eval shows the lexical ranking failing |
| Parallel attempts | The benchmark shows a task class where one attempt often fails |
| Rule-grounded review for medium-risk specs that cite business rules (ADR 0022) | The review measurement flags the wrong decoys without flagging the correct pilot changes |
| Parallel checks (lint, types, tests at once), with cancellation of every process group | A repository whose type checker or linter takes a large share of verification |
| Cached check results by tree and command | Measurements show identical trees verified again |

## Not planned

- A hosted service, accounts, or telemetry.
- Model compile as a default, unless V shows a gain.
- Features justified only by completeness.
