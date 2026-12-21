# Contributing to JAMNIK

Thank you for helping. This page covers the setup, the checks every change passes, and how the project makes decisions. By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Report a bug.** Open an issue with the bug template. Include `jamnik --version`, the output of `jamnik doctor`, and the smallest steps that show the problem. Never paste secrets or private code.
- **Propose a change.** For anything larger than a fix, open an issue first so the design can be agreed before you write code.
- **Improve the docs.** Corrections and clearer wording are always welcome.
- **Report a security issue** privately, as [SECURITY.md](SECURITY.md) describes. Do not open a public issue.

## The repository

| Path | What it is |
| --- | --- |
| `src/jamnik/` | Core, in Python: compiler, repository scan, verification, headless loop, memory, the `jamnik serve` protocol |
| `tests/` | Core tests. They make no model calls; agent CLIs are replaced by fakes (`tests/agent_fakes.py`) |
| `evals/` | Measurements of output quality. Model-backed evals need an approved budget ([RESOURCE-POLICY](docs/RESOURCE-POLICY.md)) |
| `desktop/` | The macOS app: a Tauri shell (`src-tauri/`, Rust) and a React UI (`src/`, TypeScript) |
| `assets/brand/` | The mark and its generator |
| `docs/` | Product, architecture, contracts, decisions (`adr/`), current state |

Start with [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/CONTRACTS.md](docs/CONTRACTS.md).

## Set up

Core needs [uv](https://docs.astral.sh/uv/) and git:

```sh
uv sync
uv run jamnik doctor
```

The desktop app also needs Node 22.12 or newer, pnpm, and Rust (stable):

```sh
cd desktop
pnpm install
JAMNIK_CORE="uv run --project .. jamnik" pnpm tauri dev
```

`JAMNIK_CORE` points the app at your working copy of Core instead of an installed `jamnik`. Set `JAMNIK_HOME` to a scratch directory to keep test projects and runs out of your real history.

## Checks

Every pull request must pass the same checks as CI:

```sh
# Core
uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run pytest

# Desktop
cd desktop
pnpm typecheck && pnpm test && pnpm build
cd src-tauri && cargo fmt --check && cargo clippy --all-targets -- -D warnings

# Licenses (ADR 0013); rewrites desktop/THIRD-PARTY-NOTICES.md
uv run python scripts/third_party.py python
uv run python scripts/third_party.py desktop
```

A new dependency must use a license from the allow list in [ADR 0013](docs/adr/0013-dependency-licenses-and-notices.md). Commit the regenerated notices with it.

If you change a Core model that the protocol exposes, regenerate the TypeScript contract. A test fails while it is stale:

```sh
uv run jamnik serve --typescript > desktop/src/core/protocol.ts
```

## How changes are made

- **Tests assert behavior** a user or caller can observe, not implementation details. A bug fix starts with a test that fails.
- **No business rules in the desktop app.** The UI and the Rust shell present what Core reports. A rule that decides something (readiness, verdicts, what a run may do) belongs in Core, where the CLI enforces it too.
- **No unverified claims.** Docs, UI text, and pull request descriptions state what was checked and how. "Tested against fakes" and "checked in a real session" are different claims; say which one applies.
- **Decisions are recorded.** A choice that is hard to reverse or that a future contributor would question gets an ADR in `docs/adr/`: the problem, the options, the decision, the consequences, and the evidence.
- **Provider rules are code rules.** Never read or pass a provider credential, never change how an agent CLI signs in, and never retry past a limit ([ADR 0012](docs/adr/0012-provider-access-boundary.md), [PROVIDER-COMPLIANCE](docs/PROVIDER-COMPLIANCE.md)). `tests/test_provider_compliance.py` fails when a change breaks one of these rules.
- **Model calls cost money.** Tests never call a model. Anything that calls `claude` or `codex` follows [docs/RESOURCE-POLICY.md](docs/RESOURCE-POLICY.md).
- **Small, focused commits** with messages that say why. Keep pull requests to one concern.

## Writing style

Public text is in English: plain, specific, and short. Describe JAMNIK on its own terms. Mention other tools only to credit them, to explain an integration, or to report a measured result.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
