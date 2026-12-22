# Working on JAMNIK

JAMNIK compiles rough requests into grounded task specs and runs coding agents against them in a verified loop. Read `docs/ARCHITECTURE.md` before changing module boundaries, and `docs/CONTRACTS.md` before changing `ir.py`, `compiler.ground`, diagnostics, the hook, the Core protocol, or `Evidence`. Start a session from `docs/STATE.md`.

## Checks

A change is done when all of these pass and the docs that describe the changed behavior match the code:

```sh
uv run ruff format . && uv run ruff check . && uv run pyright && uv run pytest
```

A change to the desktop app or to the Core protocol also needs:

```sh
uv run jamnik serve --typescript > desktop/src/core/protocol.ts   # after any protocol model change
cd desktop && pnpm typecheck && pnpm test && pnpm test:workspace
cd desktop/src-tauri && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test
```

A new dependency must pass `uv run python scripts/third_party.py python` (or `desktop`, which also regenerates `desktop/THIRD-PARTY-NOTICES.md`). The self-contained app is built with `scripts/bundle_core.py` and `pnpm tauri build --config src-tauri/tauri.bundle-core.conf.json` (`docs/DISTRIBUTION.md`).

Local passes are not CI. After a push, check the CI run, including the macOS `sandbox` job that runs the sandbox tests with `JAMNIK_TEST_REQUIRE_SEATBELT=1`.

A change to `compiler.SYSTEM`, `compiler.Draft`, `repo.search`, or `policy.py` also needs a compiler eval before and after, with the two summaries compared in the commit message. Run the offline eval every time. A model run covers only the cases the change targets, runs once, and needs an approved budget (see below):

```sh
uv run python -m evals.compiler_eval
JAMNIK_LLM_BUDGET=2 uv run python -m evals.compiler_eval -b codex -m gpt-6.2-sol --cases vat,free-shipping
```

## Model calls are an approved budget

Read `docs/RESOURCE-POLICY.md` before running anything that calls `claude` or `codex`. In short:

- No model-backed benchmark or eval without the owner's approval. `evals/quota.py` refuses to start one unless `JAMNIK_LLM_BUDGET` covers its planned calls.
- No parallel model calls (`--workers 1`), no subagents or delegates on your own, no repeats.
- Reuse the results in `evals/results/` and `docs/OUTCOME-BENCHMARK.md`. Do not rerun finished experiments.
- Tests, linters, type checks, `evals.bench validate` and `report`, and the offline eval are free. Run them as often as needed.
- Update `docs/STATE.md` after each finished stage, so the next session can resume from it.

## Security-sensitive code

- `sandbox.py`, `trust.py`, `providers.py`, and `verify.run_command` decide what a repository's commands and the agents may do. A change there needs a test that fails without it, and an update to `docs/SECURITY-MODEL.md`.
- `guard.py` decides what an agent can read. After a change there, or a Codex update, run `tests/test_codex_contract.py` and `tests/test_guard_attacks.py` on macOS with Codex installed. CI runs them on Linux only (the `guard` job).
- Never describe an unconfined check or agent as safe. Every message about confinement comes from `sandbox.describe` or `guard.describe`.
- Shipped code never reads provider credential stores and never passes flags that bypass an agent's permissions (`tests/test_provider_compliance.py`).

## Rules the code cannot enforce

- Put a new rule in code first: a type, a grounding check with a diagnostic code, or a policy table entry. Add prose to `SYSTEM` only when the rule needs model judgment.
- A new diagnostic gets the next `J` code, a row in `docs/CONTRACTS.md`, and a test that triggers it.
- A changed decision gets a new ADR in `docs/adr/` or an amendment to the one it changes. A new term gets a `docs/GLOSSARY.md` entry. User-visible changes go in `CHANGELOG.md`.
- Tests assert what a caller observes: the rendered spec, the `TaskSpec` fields, CLI output. Use `FakeBackend` from `tests/test_compiler.py` for model output. The suite makes no network calls.
- Keep `tests/fixtures/shop` small. A test that needs a different file writes it into its temporary copy.
- Report measured numbers with the command that produced them. Label anything else as an estimate. Say which behavior was checked with a fake agent and which in a real session.
- Commits are small, one purpose each, imperative subject under 72 characters.
- `CLAUDE.md` is a symlink to this file. Edit `AGENTS.md`; writing `@AGENTS.md` into `CLAUDE.md` overwrites this file.
