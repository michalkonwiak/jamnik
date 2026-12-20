# Ledger

Invoicing on SQLite. Run tests with `uv run pytest`.

- Amounts are integer cents.
- Schema changes go in a new numbered file in `src/ledger/migrations/`. Never edit an applied migration.
- Business rules: `docs/domain.md`.
