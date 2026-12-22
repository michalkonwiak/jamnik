# Dogfooding: JAMNIK on JAMNIK

What happened when JAMNIK was used to develop itself. Each entry says what was done, what JAMNIK did, and whether it helped or got in the way. Entries are facts from real use, not plans. Model calls follow the approved budget ([RESOURCE-POLICY.md](RESOURCE-POLICY.md)), so this log starts with the parts that need none: offline compile, `verify`, `doctor`, and `trust`.

## 2026-12-22: semantic verification change (offline compile and `verify`)

Change: the old-tests check, the rule-grounded review prompt, and the benchmark replay and review commands. 20 files.

| # | What JAMNIK did | Helped or hurt | Action |
| --- | --- | --- | --- |
| 1 | `jamnik trust --show` listed `uv run ruff format .` as a check command | Hurt, mildly: a formatter rewrites files, so the prompt suggests a check that changes the tree. `verify` runs only the test, lint, and typecheck roles, so nothing was rewritten | Open: list only the commands `verify` runs |
| 2 | Offline compile read "dodaj … review oparte na regułach" as a read-only `review`; `verify` refuted the whole change as "modified a read-only task" | Hurt: a false refusal on the first try | Fixed: a build verb outranks "review" (`policy.classify`, `tests/test_policy.py`). Offline compiler eval before and after: identical (kind accuracy 1.0, file recall 1.0, `evals/results/compiler-offline-default-x1-20261222T1402*.json`) |
| 3 | After the fix the same request is classified `docs`, because "dokumentacji" ties with "dodaj" | Neutral: `docs` is not read-only, so nothing is refused; the workflow text is lighter than a feature's | Open: lexical kind for mixed requests stays approximate |
| 4 | `verify` refuted `DoD-test`: `test_provider_compliance` scanned the third-party code that `evals/real` clones into a gitignored cache, and flagged a new network call in a benchmark script | Helped: a real failure the targeted test runs had missed | Fixed: the scan skips the cache; the one maintainer script that reads public issue titles is named as an exception in the test |
| 5 | `Tests-edited` held the run because the old version of `test_decoys_…` fails on the new code | Helped as designed: the assertion was changed on purpose (the decoy is now caught), and the finding asked for one look | None |
| 6 | Full `verify` took 2 min 2 s, sandboxed | Cost: the same suite runs in about 80 s unsandboxed | Measure where the time goes before changing anything |

Not yet dogfooded: headless runs (each costs agent calls), the desktop app, MCP.
