# 0023. The change report: behavior delta, evidence basis, and runner adapters

Status: accepted, 2026-12-22. Extends ADR 0022.

## Context

After a run, the person deciding whether to take a change needs answers, not logs: what changed in the software's behavior, which of it they asked for, what was verified, what was not, and whether the change can be taken within that evidence.

Before this decision the answers were scattered. Verdicts were one flat list of confirmed, refuted, and inconclusive findings. The behavior inventory (ADR 0022) showed only added behavior. Review findings were printed apart from everything else. Nothing said which findings rested on a run command and which on a model's opinion. An inconclusive finding could mean "waiting for your decision" or "nobody could check this", and the person could not tell which. The behavior inventory read only pytest output, with a pytest check inside `verify.py`.

## Decision

1. **Behavior delta** (`behavior.py`, `Bundle.behavior`). Tests are read as statements about behavior, not as proof the change is right. Each side runs against the other side's code:
   - `added`: the change's test modules fail on HEAD, run in a temporary worktree (ADR 0022). `added_files`: its test files that do not load there.
   - `changed` and `removed`: old versions of tests the change edited or removed fail on the changed code. This reuses the old-test runs of `Tests-intact` (ADR 0022); no extra run.
   - `untested`: changed source files no test module imports, directly or not, or names. This comes from `selection`'s import graph, which errs towards calling a file tested.
   - `notes`: why something could not be determined. `added: null` means not determined, never "nothing added".
2. **Evidence basis on every finding** (`verify.Finding`): `basis` is `executed` (a command's exit code or output), `static` (git, the diff, the code), `observation` (only a person can check), or `model`. `decision` marks an inconclusive finding that waits for the person rather than for evidence. `limits` says what the finding does not show; `action` says what the person can do. Only `executed` and `static` findings confirm or refute.
3. **One report** (`report.py`, `jamnik verify`, headless run reports, `RunView.report` in protocol 1.2). Each item has a standing:
   - `problem`: a check confirmed it.
   - `decide`: waits for the person.
   - `risk`: a possible problem nobody confirmed. Every model finding is one, and so is untested changed code.
   - `unverified`: not enough evidence.
   - `confirmed`.

   Items are ordered by what the person must do. The advice is `hold` when any problem is confirmed and `read` when anything else needs the person. It is `take` only when every item is confirmed, and is then worded "within that evidence". A report with no items is `read`, never `take`. The Core computes all of it; the CLI and the desktop only lay it out.
4. **Runner adapters** (`runners.py`). A runner is one table entry with:
   - how to find it in a test command;
   - how to run single test files (`Command.narrow`);
   - flags that change only what it prints (`report_args`);
   - a parser from output to failed test ids and unloadable files (`Outcome`).

   pytest has all four. vitest and jest narrow but are not parsed yet, so the delta says "not determined" for them. Adding Go (`go test -run`, by package), Cargo (`--test`), JUnit through Gradle or Maven (`--tests`), or `dotnet test --filter` means adding an entry whose `narrow` maps files to the runner's smallest unit and whose parser reads its summary. This is not a plugin system: there is no loading, no registry, no configuration.

What is not done:

- No model decides whether a behavior was requested. The delta goes to the person next to the request.
- Behavior no test exercises does not appear in the delta; the report says so.

## Evidence

No model calls. Each item comes from a command recorded in the repository:

- Replay of the 4 pilot changes (`uv run python -m evals.bench replay evals/results/pilot-1-raw-diagnostic.jsonl --out evals/results/pilot-1-replay-report.json`): all 4 correct changes get `take`. Each lists its added behavior, and the volume-discount change lists the unrequested free-shipping test.
- Decoys (`uv run python -m evals.bench decoys --out evals/results/decoys-report-20261222.json`): none of the 8 wrong solutions gets `take`. 5 get `hold`. 3 get `read`, but only because they changed no test, so what they add could not be determined. Their errors were not detected. The `test-rewritten` decoy shows `test_stock_value_is_at_unit_cost` under `changed`: earlier behavior the change altered.
- The decoys are hand-written and add no tests, while the pilot changes all added tests. The `take`/`read` split here tracks "added tests or not" as much as "right or wrong". It does not measure the report on real wrong changes.

## Consequences

- Protocol 1.2: `Bundle.behavior`, new `Finding` fields, and `RunView.report` are additive; a 1.1 client ignores them.
- A run that changes code without tests is never `take`: its added behavior is not determined. That is intended. The person learns why and what to do.
- `run_command` takes `report=True` to add a runner's print-only flags to a narrowed run; nothing else about the argv changes ([SECURITY-MODEL.md](../SECURITY-MODEL.md)).
