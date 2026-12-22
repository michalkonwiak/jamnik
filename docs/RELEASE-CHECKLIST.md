# Release checklist: v0.1.0

What must be true before the maintainer tags `v0.1.0`, and the evidence for each item. Update the status when evidence changes. Agents do not tag or publish; the maintainer does (see the last section).

Status:
- **done**: verified, with the evidence named.
- **fakes**: verified only with scripted agents or in tests, not in a real session.
- **open**: not done or not verified.
- **maintainer**: needs a decision, an account, or a credential only the maintainer has.

Last reviewed: 2026-12-22, at commit `ad30da1`.

## Security

| Item | Status | Evidence |
| --- | --- | --- |
| Nothing from an untrusted or changed repository runs | done | `tests/test_trust.py` with real check commands, git hooks, and fsmonitor; mutation checks (ADR 0015) |
| Check commands are confined on macOS | done | `tests/test_sandbox.py` runs real checks against each rule; review in `docs/SECURITY-MODEL.md` "Sandbox review (2026-12-22)" |
| Without a sandbox, no message calls a check safe | done | `sandbox.describe` is the only wording; tests cover `trust --show`, `doctor`, `verify`, and run reports |
| Linux and Windows checks run unconfined | open (accepted) | Documented as a remaining risk in `docs/SECURITY-MODEL.md`; every report says "WITHOUT a sandbox" |
| Secrets do not reach check output, evidence, or diffs | done | `providers.redact` and secret-filtered `runs.diff`; tests in `test_sandbox.py` and `test_loop.py` |
| A run commits only the tree it verified | done | `verified_tree`; two tamper tests in `tests/test_loop.py` |
| Agent CLIs cannot be launched with bypass flags | done | `providers.launch`; `tests/test_trust.py`, `tests/test_provider_compliance.py` |
| Claude Code and Codex honor the deny rules and the worktree path | open | Rests on their documentation; needs one real run each (needs a model budget) |
| Vulnerability disclosure process | done | `SECURITY.md` |
| Dependency vulnerability scan | done 2026-12-22, rerun before tagging | No known vulnerabilities: `uvx pip-audit -r <(uv export --frozen --no-dev --no-hashes --no-emit-project) --no-deps --disable-pip`, `pnpm audit --prod` in `desktop/`, `cargo audit` in `desktop/src-tauri` (388 crates, no warnings) |

## Stability

| Item | Status | Evidence |
| --- | --- | --- |
| Python suite, lint, types | done | 315 tests, ruff, and pyright clean locally; CI `check` job green on `ad30da1` |
| Sandbox tests run in CI on macOS | done | `sandbox` job on `macos-15-intel` with `JAMNIK_TEST_REQUIRE_SEATBELT=1`, green on `ad30da1`. Its first run found the two bugs fixed in `69db759` and `ad30da1` |
| Desktop suite runs in CI | done | `desktop` job on `ubuntu-latest`: license gate, typecheck, vitest, output check, build, `test:workspace`, fmt, clippy; green on `237a6f4`, `29223bd`, and `ad30da1` |
| Headless run: first turn, fix turn, resume, review | done | Real sessions with Codex and Claude Code, 2026-12-21 (`evals/results/headless-real-*.json`) |
| Unattended high-risk run | open | Fixed after a real stall; the fix is verified on fakes only (needs about 2 model calls) |
| A run is verified only when every repository check passed | done | `69db759`; an inconclusive check (timeout, sandbox denial) ends the run `inconclusive`. Found by the first macOS CI run |
| Test selection never turns a failure into a pass | done | `tests/test_selection.py`; mutation checks (ADR 0018) |
| Stale facts are kept from agents | done | `tests/test_memory.py`; doctor on JAMNIK itself reports no false alarms |
| Interrupt and recover a run in the desktop app | fakes | Desktop regression suite with a scripted agent; the native flow with a real agent is not checked |

## Installation and first run

| Item | Status | Evidence |
| --- | --- | --- |
| The app works without a separate Core install | done | Fresh-user launch of the bundled app with an empty home directory (ADR 0019, `docs/DISTRIBUTION.md` "Checked by hand") |
| CLI install with uv | done | `uv tool install git+https://github.com/...` into an empty tool directory, 2026-12-22 |
| `jamnik` on PATH from the app | done | `doctor` prints the `ln -s` command; the linked launcher runs |
| `doctor` names every missing piece with its fix | done | `tests/test_cli.py`, `tests/test_sandbox.py`, `tests/test_bundle_core.py` |
| Opening a downloaded, quarantined, unsigned `.dmg` | open | Not checked; README tells users to build from source until signing exists |
| An agent run from the bundled Core in the app | open | Needs a model call; the protocol and `doctor` were checked with the bundled Core |
| Updating | open (accepted for 0.1.0) | No automatic updates; a new `.dmg` replaces the app. The app detects a Core with another protocol major version |

## CI/CD

| Item | Status | Evidence |
| --- | --- | --- |
| Every CI job reaches a runner | done | Since `237a6f4`; macOS arm64 runners had not picked up a job since `41f8d75` |
| Release workflow builds the `.dmg` with the bundled Core | open | Never run. Run it by hand (Actions → release → Run workflow) before tagging; it uploads artifacts without a release |
| Bundled-Core license gate in the release build | done locally | `scripts/bundle_core.py` fails on a disallowed license; 49 components passed |
| Version check across the four manifests | done | All four say `0.1.0`; the release workflow checks them on a tag |

## Documentation

| Item | Status | Evidence |
| --- | --- | --- |
| README install and quick start | done | Updated for the bundled app, 2026-12-22 |
| Agent instructions | done | `AGENTS.md` restored in `4c339a7` |
| ADRs for every changed decision | done | 0017 to 0019, amendments to 0009 and 0013 |
| `CHANGELOG.md` ready for a release | open | Has both `[Unreleased]` and `0.1.0 (unreleased)`; merge them into one `0.1.0` section with the date when tagging |
| `docs/STATE.md` current | done | Updated 2026-12-22 |

## Licenses and legal

| Item | Status | Evidence |
| --- | --- | --- |
| Project license | done | MIT, `LICENSE` |
| Dependency licenses on the allow list, notices in the app | done | `scripts/third_party.py` in CI; `scripts/bundle_core.py` for the Python runtime (ADR 0013, amended) |
| No claim of legal compliance | done | `docs/PROVIDER-COMPLIANCE.md`, `docs/legal/` |
| Trademark search for "JAMNIK" | maintainer | `docs/legal/NAME-AVAILABILITY.md`; registers were not searched |
| Provider answers on automated use with consumer plans | maintainer | `docs/legal/PROVIDER-QUESTIONS.md`, not sent |

## Compatibility

| Item | Status | Evidence |
| --- | --- | --- |
| macOS 13 or newer, Apple Silicon (app) | done on 27.2 | Only checked on macOS 27.2.1; older versions untested |
| Intel Macs | open (accepted) | No Intel build; documented in ADR 0019 |
| Core on Python 3.12 and 3.13 | partial | CI runs uv's default Python; the bundle uses 3.13.18; 3.12 not tested in CI |
| Linux CLI | done | CI `check` job on Ubuntu; checks run unconfined there |
| Claude Code and Codex CLI versions | done | `capabilities.probe` reports flags a CLI no longer lists; checked against installed versions on 2026-12-21 |

## Product value

| Item | Status | Evidence |
| --- | --- | --- |
| README states only measured benefits | done | "What is not proven yet" paragraph; ADR 0020 |
| Value against the agent alone shown on tasks with headroom | open | [VALIDATION.md](VALIDATION.md); needs budget. Not a release blocker if the README keeps saying it is unproven |
| Closed beta run | open | [BETA.md](BETA.md); needs the maintainer to invite testers |
| A real demonstration (recording of a real run) | open | Needs one real session; no recording of a fake agent will be published as a demo |

## Real user scenarios

Each needs a real session. None needs a benchmark; together they need a small model budget.

| Scenario | Status |
| --- | --- |
| New user: download the app, open a repository, trust it, compile, run with Codex, take the change | open |
| Same with Claude Code | open |
| A run whose first turn fails a check and passes after a fix turn | done (2026-12-21, CLI) |
| A run interrupted (app quit) and resumed | fakes |
| A repository with a slow suite, where test selection refutes early | fakes |
| A memory that went stale after a rename | fakes |
| A repository on Linux, CLI only | open |

## Signing

| Item | Status | Evidence |
| --- | --- | --- |
| Developer ID certificate and notarization secrets | maintainer | `docs/DISTRIBUTION.md` lists the six secrets |
| Every Mach-O under `Resources/core` signed; notarization accepted | open | Untested; ADR 0019 |

## Tagging (maintainer only)

1. Every row above is done, accepted, or deliberately deferred in `CHANGELOG.md` under "Known limitations".
2. Run the release workflow by hand and install the uploaded `.dmg` on a clean account.
3. Merge the changelog sections, commit, then `git tag v0.1.0 && git push origin v0.1.0`.
4. Review the draft release and publish it.
