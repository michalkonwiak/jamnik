# Working on JAMNIK

JAMNIK compiles rough requests into grounded task specs. Read `docs/ARCHITECTURE.md` before changing module boundaries, and `docs/CONTRACTS.md` before changing `ir.py`, `compiler.ground`, diagnostics, or the hook.

## Checks

A change is done when all of these pass and the docs that describe the changed behavior match the code:

```sh
uv run ruff format . && uv run ruff check . && uv run pyright && uv run pytest
```

A change to `compiler.SYSTEM`, `compiler.Draft`, `repo.search`, or `policy.py` also needs a compiler eval before and after, with the two summaries compared in the commit message. Model output varies between runs, so use 3 repeats:

```sh
uv run python -m evals.compiler_eval -b codex -m gpt-6.2-sol --repeats 3
```

## Rules the code cannot enforce

- Put a new rule in code first: a type, a grounding check with a diagnostic code, or a policy table entry. Add prose to `SYSTEM` only when the rule needs model judgment.
- A new diagnostic gets the next `J` code, a row in `docs/CONTRACTS.md`, and a test that triggers it.
- Tests assert what a caller observes: the rendered spec, the `TaskSpec` fields, CLI output. Use `FakeBackend` from `tests/test_compiler.py` for model output. The suite makes no network calls.
- Keep `tests/fixtures/shop` small. A test that needs a different file writes it into its temporary copy.
- Report measured numbers with the command that produced them. Label anything else as an estimate.
- Commits are small, one purpose each, imperative subject under 72 characters.
