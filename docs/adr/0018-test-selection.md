# 0018. Test selection fails fast and never passes early

Status: accepted, 2026-12-22

## Context

A headless run verifies after every agent turn. On a repository whose suite takes minutes, a failing round waits for the whole suite before the agent sees the failure. Selecting only the tests a change can affect would save that time, but a selection that misses a dependency turns a regression into a pass. Python and TypeScript both allow dependencies a static import graph cannot see: dynamic imports, string references in mocks, shared fixtures, path aliases, and workspace packages.

## Decision

1. `selection.select(repo, changed)` returns the test modules that can observe a change, or no selection with the reason the scope is unknowable.
2. The graph errs towards more tests. It follows imports transitively, keeps every file an ambiguous module name could mean, treats a file with dynamic imports (`importlib.import_module`, `__import__`, non-literal `import()` or `require()`) as depending on everything, and adds every test that names a changed module in a string (`mock.patch("shop.cart.total")`).
3. There is no selection when a changed file is not Python or JS/TS source, is shared setup (`conftest.py`, `__init__.py`, `index.*`, setup or config files), was deleted or renamed, when a JS/TS change meets path aliases, workspaces, or import maps, when the scan stopped at its file cap, or when no test depends on the change.
4. `verify` uses a selection only when the last full run of the test command took 30 s or more (`store.check_times`). The selected tests run first. If they fail, the test check is refuted and the full suite does not run. If they pass, the full suite runs and its result is the verdict. A selection can make a failing round faster; it cannot make a pass.
5. A narrowed run is the trusted test command plus test files only: each must be a test module the scan found and none may start with `-`. Only commands that accept files are narrowed: pytest, vitest, jest, and `npm`/`pnpm`/`yarn test` when the script is a single vitest or jest command. A Makefile target is never narrowed.
6. The evidence of a narrowed run lists its files (`Evidence.selected`).

## Consequences

- A passing round costs the selected tests plus the full suite. Selection pays off only on rounds that fail, which is why it is limited to slow suites.
- A selected test that fails only when run in isolation (it depends on another test's side effects) refutes the check. That test has a real bug, but the agent may spend a fix turn on it.
- Selection never applies on the baseline run, which always runs the full suite.
- On JAMNIK itself a change to one module selects 11 to 15 of 18 test files, because the CLI module imports most of the package; the selection is conservative by design.
- Verified by `tests/test_selection.py`, with a scripted `pytest` that logs its arguments. Removing the transitive closure, the string references, the dynamic-import rule, the shared-setup fallback, or the ambiguous-name rule, or treating a passing selection as final, makes a test fail.
