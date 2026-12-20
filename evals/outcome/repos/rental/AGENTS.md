# Rental

Car rental back office. Python 3.12, no dependencies. Run tests with `uv run pytest`.

- Business rules live in `docs/`. Decisions live in `docs/adr/`. When code and docs disagree, docs win.
- `src/rental/legacy/` serves the v1 partner API until 2027. Do not change it.
- Money is integer grosze.
