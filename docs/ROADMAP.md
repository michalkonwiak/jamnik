# Roadmap

What comes next and what has to be true before it starts. A feature is added when evidence shows the need and kept when evidence shows the benefit ([ADR 0020](adr/0020-verified-delegation.md)). Current status in detail: [STATE.md](STATE.md).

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

## Next: V. Prove the value (needs budget)

The gate for everything below. Plan: [VALIDATION.md](VALIDATION.md).

1. Build tasks with headroom (free): diagnostic tasks and decoys in the `warehouse` fixture are built; bug-fix tasks from real repositories, selected by a rule fixed in advance, are next. The `raw-retry` control arm is built.
2. Staged pilot, each stage approved separately ([VALIDATION.md](VALIDATION.md) "Budget"). Stage 1 done: no headroom on the diagnostic fixture. Next: the rule-grounded review measurement (7 calls), then stage 3 on 20 real tasks from werkzeug and click once the harness runs them.
3. Main run on representative and holdout tasks: `raw`, `raw-retry`, `jamnik-offline`, `jamnik-loop`, sized from the pilot.
4. Publish the results, negative ones included, with a cause for every JAMNIK loss. Then decide on model compile (keep or remove) and on the compiler's scope.

Exit: a holdout result for silent failures, first pass, regressions, tokens, and interventions, against `raw` and `raw-retry`.

## Next: R. Release v0.1.0 (in parallel with V)

1. Run the release workflow by hand and install its `.dmg` on a clean account.
2. Closed beta ([BETA.md](BETA.md)), two weeks.
3. Close or document every row of the [release checklist](RELEASE-CHECKLIST.md).
4. The maintainer tags and publishes. Agents never do.

## After V, only where the evidence points

| Candidate | Starts when |
| --- | --- |
| Retry a run with the other agent | The beta or the benchmark shows runs that one agent fails and the other might pass |
| Learning from refuted checks: recurring failures become memory candidates | Testers repeat the same fix turn across tasks |
| Live agent output inside a turn | Testers report waiting without knowing what is happening |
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
