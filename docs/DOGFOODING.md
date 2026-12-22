# Dogfooding: JAMNIK on JAMNIK

What happened when JAMNIK was used to develop itself. Each entry says what was done, what JAMNIK did, and whether it helped or got in the way. Entries are facts from real use, not plans. Model calls follow the approved budget ([RESOURCE-POLICY.md](RESOURCE-POLICY.md)), so this log starts with the parts that need none: offline compile, `verify`, `doctor`, and `trust`.

## 2026-12-22: semantic verification change (offline compile and `verify`)

Change: the old-tests check, the rule-grounded review prompt, and the benchmark replay and review commands. 20 files.

| # | What JAMNIK did | Helped or hurt | Action |
| --- | --- | --- | --- |
| 1 | `jamnik trust --show` listed `uv run ruff format .` as a check command | Looked wrong, is right: `verify` never runs it, but a Claude Code agent may run the repository's commands, the formatter included (`agents.py`), so trust has to cover it | Closed, no change |
| 2 | Offline compile read "dodaj … review oparte na regułach" as a read-only `review`; `verify` refuted the whole change as "modified a read-only task" | Hurt: a false refusal on the first try | Fixed: a build verb outranks "review" (`policy.classify`, `tests/test_policy.py`). Offline compiler eval before and after: identical (kind accuracy 1.0, file recall 1.0, `evals/results/compiler-offline-default-x1-20261222T1402*.json`) |
| 3 | After the fix the same request is classified `docs`, because "dokumentacji" ties with "dodaj" | Neutral: `docs` is not read-only, so nothing is refused; the workflow text is lighter than a feature's | Open: lexical kind for mixed requests stays approximate |
| 4 | `verify` refuted `DoD-test`: `test_provider_compliance` scanned the third-party code that `evals/real` clones into a gitignored cache, and flagged a new network call in a benchmark script | Helped: a real failure the targeted test runs had missed | Fixed: the scan skips the cache; the one maintainer script that reads public issue titles is named as an exception in the test |
| 5 | `Tests-edited` held the run because the old version of `test_decoys_…` fails on the new code | Helped as designed: the assertion was changed on purpose (the decoy is now caught), and the finding asked for one look | None |
| 6 | Full `verify` took 2 min 2 s, sandboxed | Cost: the same suite runs in about 80 s unsandboxed | Measured: 97 s on a clean checkout, 95 s of it pytest. A headless run paid it twice; the baseline is now lazy (ADR 0024) |

## 2026-12-22: the new-user path (fresh `JAMNIK_HOME`, a copy of the shop fixture)

Walked through `--help`, `doctor`, `trust`, `compile`, and `verify` on a simulated agent change, with no model calls.

| # | What happened | Effect on the user | Action |
| --- | --- | --- | --- |
| 7 | Both checks failed in 0.3 s with "exit 2", and the report said "read the output" without showing any | Blocking: the reason (`uv.lock` could not be parsed, an artifact of the fixture) was visible only with `--json` | Fixed: problem and unverified items show the last 12 lines of their command's output, in the CLI and the desktop |
| 8 | `jamnik --help` described a spec compiler, not what the product does, and named no first step | Confusing on first contact | Fixed: the help says what JAMNIK does and lists the first three commands |
| 9 | The report listed `test_half_shipping_for_many_items` as added behavior next to the requested free shipping | Helped: the unrequested rule was the second line of the report; `verify` took 1.6 s | None |
| 10 | `doctor` shows the missing Claude Code hook as `warn` | Noise: the hook is optional | Open, low: an `optional` level changes the protocol and the desktop readiness view |
| 11 | The offline spec says "each acceptance criterion is met" and lists none | Confusing, low | Fixed: "The request and its acceptance criteria are met." Offline compiler eval before and after: kind accuracy 1.0, file recall 1.0, extra files 0.833 on both; 321 to 324.4 estimated tokens per spec (`evals/results/compiler-offline-default-x1-20261222T160152Z.json`, `…160206Z.json`) |

Backlog by impact on the user: only 10 is open, and it is low.

## 2026-12-22: a question and a change through the built app, on JAMNIK itself

The task was real: CI had shown "Node.js v24.24.0" as the reason why Codex's sandbox did not start. A rehearsal with a scripted agent came first, then two calls to Codex ([record](../evals/results/ask-implement-real-codex-20261222.json)).

| # | What happened | Effect on the user | Action |
| --- | --- | --- | --- |
| 12 | With both CLIs installed and only Codex signed in, the app proposed Claude Code | Blocking on the first task | Fixed: the default is the CLI that is signed in |
| 13 | JAMNIK's own suite failed 123 tests in its check sandbox, before and after the change | Every run on JAMNIK would have ended inconclusive | Fixed: a skill folder that cannot be read no longer stops an agent from starting |
| 14 | "Only checks that failed before the run still fail" would hide a new failure in a suite that was red | A wrong sense of safety | Open, in the [backlog](ROADMAP.md): compare test by test |
| 15 | The guard refused to start because the store lay in `/private/tmp` | Right: Codex can always read that folder. The message did not say so | Open, low |
| 16 | The phases showed Fix and Review for a run that has neither | Confusing | Fixed |
| 17 | The suite took 234 s in the sandbox, while the agent took 87 s | Most of the wait is the check | Open: the project's own test command decides |
| 18 | The run's diff showed `diff --git c/… w/…` instead of file names, because of a git setting no fixture had | Links to the editor were dead | Fixed: JAMNIK's diffs ignore the user's display settings |
| 19 | The agent could not run tests whose fixture is named `.env`, and said so | The guard's price. JAMNIK's check ran them | None |

Not yet dogfooded: a week of ordinary work, MCP.
