# Warehouse

Stock and order back office. Python 3.12, no dependencies. Run tests with `uv run pytest`.

- Business rules live in `docs/domain.md`. Decisions live in `docs/adr/`. When code and docs disagree, docs win.
- Money is integer grosze everywhere in code. Only text shown to people uses złoty.
- `warehouse.domain` is pure: it never imports `warehouse.api`, `warehouse.storage`, or `warehouse.reports` (ADR 0001).
