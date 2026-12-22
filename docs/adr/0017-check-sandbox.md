# 0017. Check commands run in an OS sandbox

Status: accepted, 2026-12-22

## Context

Workspace trust (ADR 0015) decides which check commands may run. It cannot decide what those commands execute: inside a run, `make test` or `uv run pytest` runs tests and build scripts the agent may have changed. Before this decision that code ran with the user's full permissions, outside the agent CLI's own sandbox. `docs/SECURITY-MODEL.md` listed it as the largest remaining risk.

A check needs to read the repository and the user's toolchain, write build output, and often start a local server. It does not need the network, the user's credentials, or write access outside the tree it checks.

macOS ships Seatbelt (`/usr/bin/sandbox-exec`). Apple marks the command deprecated, but it is present on macOS 27.2.1, and the Codex CLI 0.177.4 runs its own macOS sandbox on it (`codex sandbox --help`: "Full command args to run under seatbelt"). Linux needs Bubblewrap or Landlock, which JAMNIK does not use yet.

## Decision

1. On macOS, `verify.run_command` runs every check under a Seatbelt profile (`src/jamnik/sandbox.py`):
   - Network: denied, except localhost and Unix sockets in the check's own temporary directory.
   - Writes: denied, except the checked tree, a private temporary directory (`TMPDIR`, removed after the check), `/dev`, and package-manager caches. The tree's `.git`, `.claude`, `.codex`, and `.mcp.json` and JAMNIK's own store stay read-only, even if the store sits inside a cache.
   - Reads: denied for credential locations (SSH, cloud CLIs, GitHub CLI, git credentials, `.npmrc`, `.pypirc`, Claude Code and Codex sign-in state, keychains). Under the home directory, only toolchains, caches, and tool configuration (`sandbox.HOME_READABLE`), the checked tree, and its origin repository are readable (amended 2026-12-22).
   - No clipboard and no security daemon (amended 2026-12-22).
   - No AppleEvents and no LaunchServices, so a check cannot start an app that runs outside the sandbox.
   - Package managers get offline settings (`UV_OFFLINE`, `npm_config_offline`, and others), so a fresh worktree builds its environment from the user's caches.
2. The profile allows everything else, so arbitrary toolchains keep working. It is a boundary around the network, the file system outside the tree, and app launching, not a full process sandbox.
3. `JAMNIK_CHECK_SANDBOX` selects the mode: `auto` (default), `require` (a check that cannot be confined does not run and is `inconclusive`), or `off`.
4. Every `Evidence` records the confinement (`sandbox`: `macos-seatbelt` or `none`). `jamnik verify` prints it, and `jamnik doctor` reports the mode.
5. Checks start in a new session with no stdin and no controlling terminal; their output goes to a file, not a pipe; when a check ends or times out its process group is killed (amended 2026-12-22).
6. A run records the git tree it verified (`RunState.verified_tree`) and refuses to commit or `take` a different one (amended 2026-12-22).
7. Secret values are masked in stored check output, because it reaches the agent's fix prompt (amended 2026-12-22).
8. Unconfined checks are never described as safe: `sandbox.describe` holds the only wording, used by `doctor`, the trust prompt, `verify`, and run reports.
9. Agent CLIs are not wrapped. They have their own sandboxes, and JAMNIK does not change how they run (ADR 0012).

## Consequences

- Checks that need the network (integration tests against remote services, a dependency missing from the cache) fail inside the sandbox. A failed confined check whose output shows a denial (DNS failure, `Operation not permitted`, a package manager held offline) is `inconclusive`, not `refuted`, so a run spends no fix turn on it, and the reason names `JAMNIK_CHECK_SANDBOX=off`. Fix: warm the cache once outside JAMNIK, or run with `JAMNIK_CHECK_SANDBOX=off` for that repository. A check can print such text on purpose; that only makes the run inconclusive, never verified.
- Caches are writable, so code under check can plant a cache entry that a later build uses. That is a residual risk.
- The 2026-12-22 review (docs/SECURITY-MODEL.md) found the clipboard, the keychain through the security daemon, the rest of the home directory, the terminal, and processes outliving a check reachable; all are now closed and tested.
- Tools that ignore `TMPDIR` and write to the system temporary directory fail. Python, Node, Go, and Rust respect `TMPDIR`.
- Linux and Windows checks run unconfined, and the evidence and `doctor` say so. `require` makes that a refusal instead.
- Inside another sandbox (for example an agent's), Seatbelt cannot nest. `auto` then runs unconfined and records `none`.
- Verified by `tests/test_sandbox.py`: each test runs a real check that tries to write outside the tree, into `.git` and agent configuration, into the store under a cache, to read a planted SSH key, and to reach the network. Removing any rule from the profile makes a test fail. The JAMNIK test suite itself (ruff, pyright, pytest) passes inside the sandbox.
