# Distribution

How JAMNIK reaches users, what a release contains, and what is still missing.

## What a user installs

| Part | How | Notes |
| --- | --- | --- |
| Core and CLI (`jamnik`) | `uv tool install git+https://github.com/michalkonwiak/jamnik`, or the wheel from a release | Python 3.12 or newer, managed by uv. macOS and Linux. |
| Desktop app | `JAMNIK_<version>_aarch64.dmg` from a release, or built from source | macOS 13 or newer on Apple Silicon. Runs the installed `jamnik`. |
| Agent CLIs | Installed and signed in by the user | Claude Code (`claude`), Codex (`codex`), or both. JAMNIK never handles their credentials. |

The desktop app finds Core in this order: the `JAMNIK_CORE` environment variable (a command line), `~/.local/bin/jamnik` (uv's default), `/opt/homebrew/bin/jamnik`, `/usr/local/bin/jamnik`, then the login shell's `PATH`. If none is found, the app shows the install command. If Core speaks a different major protocol version, the app asks to update it.

## Building from source

```sh
uv tool install .                 # Core, from the repository root
cd desktop && pnpm install
pnpm tauri build                  # .app and .dmg under src-tauri/target/release/bundle/
```

A local build is not quarantined by macOS, so it opens without a Gatekeeper prompt.

## Releases

Pushing a tag `v<version>` runs `.github/workflows/release.yml`:

1. It checks that the tag matches the version in `pyproject.toml`, `desktop/package.json`, `desktop/src-tauri/Cargo.toml`, and `desktop/src-tauri/tauri.conf.json`.
2. It runs the full test suite.
3. It builds the Core wheel and source distribution with `uv build`, and the desktop `.dmg` on macOS (Apple Silicon).
4. It writes `SHA256SUMS` for every artifact and creates a **draft** GitHub release with them. A maintainer reviews the draft and publishes it.

Version numbers move together: Core, the desktop app, and the tag share one version. Update all four files in one commit, add the release notes to `CHANGELOG.md`, then tag.

## Signing and notarization

Release builds are **not signed or notarized yet**. macOS will refuse to open a downloaded unsigned app until the user allows it in System Settings → Privacy & Security, so until signing is in place the README recommends building from source.

Signing needs an Apple Developer ID certificate, which belongs to the maintainer's Apple developer account. The release workflow signs and notarizes when these repository secrets are present, and skips both otherwise:

| Secret | Content |
| --- | --- |
| `APPLE_CERTIFICATE` | The Developer ID Application certificate, `.p12`, base64-encoded |
| `APPLE_CERTIFICATE_PASSWORD` | Its export password |
| `APPLE_SIGNING_IDENTITY` | For example `Developer ID Application: Name (TEAMID)` |
| `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID` | Apple ID, app-specific password, and team id for notarization |

These are the variables the Tauri CLI reads ([Tauri: macOS code signing](https://v2.tauri.app/distribute/sign/macos/)).

## Known gaps

- Core is installed separately from the app. Bundling Core inside the app (a self-contained Python runtime as a Tauri sidecar) would make the `.dmg` the only download; it is on the roadmap.
- No automatic updates. Users install new releases by hand.
- No Homebrew formula or cask yet.
- No Windows or Linux desktop build. The CLI runs on Linux.
