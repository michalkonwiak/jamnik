# 0019. The desktop app carries its own Core

Status: accepted, 2026-12-22

## Context

Until now the desktop app ran a separately installed `jamnik` (ADR 0011). A new user had to install uv, install Core, and keep both versions in step before the app did anything. The app showed an install command when it found no Core, but an app that cannot start without a terminal step is not a desktop app.

Shipping Python inside a macOS app raises four problems:

- The interpreter must be relocatable. Console scripts that `pip` or `uv` generate carry the build machine's absolute path in their shebang.
- Every statically linked library inside the interpreter has its own license. The `install_only` archives of python-build-standalone do not carry the per-library license metadata; only the full archives do (`PYTHON.json`).
- The user's environment must not change Core. `PYTHONPATH`, `PYTHONHOME`, and user site-packages would otherwise load code that JAMNIK did not ship.
- Notarization requires every Mach-O file in the bundle to be signed.

## Decision

1. `scripts/bundle_core.py` builds `build/core/`. It writes:
   - the python-build-standalone runtime (pinned release, CPython 3.13, `install_only_stripped`, `aarch64-apple-darwin`), with both archives checked against the release's `SHA256SUMS`;
   - JAMNIK and exactly its locked runtime dependencies (`uv export --frozen --no-dev`), installed without a cache;
   - `NOTICES.md` and `VERSION`.
2. The bundle leaves out what Core never uses: headers, Tcl/Tk, the test suite, IDLE, `ensurepip`, `pip`, and the curses modules. Leaving out curses also removes ncurses, whose license is not on the ADR 0013 allow list.
3. `bin/` keeps only the interpreter names and one launcher, `bin/jamnik`, a shell script. The launcher follows symlinks back to the bundle and runs `python3 -I -m jamnik`. The script deletes every generated console script and the `direct_url.json` and `uv_cache.json` records, because each one holds a path on the build machine.
4. License notices come from the full archive's `PYTHON.json`: for each extension module, its libraries, their license expression, and their license texts. The installed distributions supply the rest. The script fails when any component's license is outside the ADR 0013 allow list.
5. `tauri.bundle-core.conf.json` adds `build/core/` to the app as `Resources/core/`. The plain `pnpm tauri build` still builds an app without Core, for development.
6. The app resolves Core in this order: `JAMNIK_CORE`, then the bundled `Resources/core/python/bin/python3 -I -m jamnik`, then the install locations ADR 0011 lists. The bundled Core matches the app's version, so it comes before any installed one. Core's own child processes (resumed runs) also start with `-I`.
7. The app cannot put the launcher on the user's `PATH`. `jamnik doctor` reports when `jamnik` is missing from `PATH` and prints the `ln -s` command for the launcher next to the running interpreter.

## Consequences

- A user who has never installed Python or uv can open the app and use Core. Checked by hand on 2026-12-22 with an empty home directory and `PATH=/usr/bin:/bin`: the app started the bundled `jamnik serve`, created its store, and Core stopped when the app quit. The symlinked launcher ran `jamnik --version` and `jamnik doctor`.
- The app grows from about 5 MiB to about 121 MiB, and the `.dmg` from about 2 MiB to about 45 MiB.
- Building a release needs network access to GitHub releases and `zstd`. The archives are cached in `build/cache/`.
- ADR 0013 now also allows Python-2.0, CNRI-Python, and bzip2-1.0.6, the licenses of CPython and libbz2.
- **Signing is unverified.** No signed build exists yet. Before a signed release, check that the Tauri bundler signs every `.so` and `.dylib` under `Resources/core`, that notarization accepts them, and whether the hardened runtime needs extra entitlements for Python. None of this has been tested.
- Only Apple Silicon. An Intel build would need the `x86_64-apple-darwin` runtime and a universal or second app.
- The bundled Core updates only with the app. A user who also installs Core with uv has two copies. The app uses its own unless `JAMNIK_CORE` says otherwise.
- `python-build-standalone`'s own `_sysconfigdata` still names its upstream build paths. They are not JAMNIK's and contain no user data.
