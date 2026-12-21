## What and why

<!-- What this changes and the problem it solves. Link the issue. -->

## How it was checked

<!-- Commands you ran and what you observed. Say whether a behavior was checked against fakes, in a real agent session, or in the running app. -->

- [ ] Core: `uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run pytest`
- [ ] Desktop (if touched): `pnpm typecheck && pnpm test && pnpm build`, `cargo fmt --check`, `cargo clippy -- -D warnings`
- [ ] `desktop/src/core/protocol.ts` regenerated if a protocol model changed
- [ ] Docs updated (STATE, CONTRACTS, an ADR for hard-to-reverse decisions)
- [ ] No model calls without an approved budget (docs/RESOURCE-POLICY.md)
