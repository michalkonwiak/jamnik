# 0013. Dependency licenses: an allow list, checked in CI, with bundled notices

Status: accepted, 2026-12-21

## Context

JAMNIK is MIT-licensed and ships in two forms:
- The Core is a Python package. Installing it pulls its dependencies, and each one installs with its own license files.
- The desktop app is a signed bundle. It contains the compiled code of about 230 Rust crates and 30 npm packages, plus a font.

Most permissive licenses, MIT and BSD for example, require their notice to travel with every copy, including binaries. A copyleft dependency would change what JAMNIK may promise its users. Before this decision nothing checked either point. The audit on 2026-12-21 found only permissive licenses, five unmodified MPL-2.0 crates, and the font's OFL-1.1 (`docs/PROVIDER-COMPLIANCE.md`, P-19 and P-20).

## Decision

- **Allow list:** MIT, MIT-0, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC, 0BSD, Zlib, Unicode-3.0, Unlicense, CC0-1.0, BSL-1.0, PSF-2.0, MPL-2.0 (unmodified files only), and OFL-1.1 (fonts).
  - A license expression passes when some choice of its `OR` branches uses only these licenses.
  - Anything else fails the build: GPL, LGPL, AGPL, SSPL, unknown licenses, and licenses with exceptions. Admitting one needs a new decision.
- **Check:** `scripts/third_party.py` (standard library only).
  - `python` mode checks the Core's runtime dependencies.
  - `desktop` mode checks the Rust crates compiled for the release target and the production npm packages, then writes `desktop/THIRD-PARTY-NOTICES.md`. That file holds each distinct license text once, with the packages it covers.
  - CI runs both modes, and the desktop job fails when the committed notices are stale.
- **Notices travel with the app.** The Tauri bundle includes `THIRD-PARTY-NOTICES.md` and JAMNIK's own `LICENSE` as resources.
- **The agent CLIs are not dependencies.** JAMNIK does not redistribute `claude` or `codex`, so their licenses do not reach JAMNIK's distribution.

## Consequences

- Adding a dependency with a license outside the list fails CI. The fix is either a different dependency or an amendment to this ADR.
- The notices file is large, about 1 MB, because many crates ship their own copy of the Apache and MIT texts with their own copyright lines. It is generated, so contributors only rerun the script.
- For 16 crates that publish no license file, the notices give the license expression from the crate metadata. The script has no copyright line to copy for them.
- No machine-readable SBOM yet (CycloneDX or SPDX). A commercial release under the Cyber Resilience Act would need one (P-24).

## Amendment, 2026-12-22: the bundled Python runtime

The desktop app now carries its own Python runtime and Core ([ADR 0019](0019-bundled-core.md)). Three licenses join the allow list, all permissive and without copyleft:

- **Python-2.0** and **CNRI-Python** cover CPython itself.
- **bzip2-1.0.6** covers libbz2, which is linked into the `_bz2` module.

A library that python-build-standalone marks as public domain passes as `public domain`. `scripts/bundle_core.py` applies the same check to every component of the bundle and writes `build/core/NOTICES.md`, which the app carries as `Resources/core/NOTICES.md`. That script runs in the release workflow, not on every push, because it downloads about 85 MB of archives.
