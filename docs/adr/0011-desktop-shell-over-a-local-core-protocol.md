# 0011. Desktop app: a Tauri shell over a local Core protocol

Status: accepted, 2026-12-21

## Context

JAMNIK's logic lives in the Python Core: compile, repository intelligence, the headless loop, verification, memory. The CLI, the MCP server, and the Claude Code hook are thin shells over it. A desktop workspace needs the same Core with a native window, process supervision, and a UI that can show long runs as they happen, without a second implementation of any rule and without opening a network service on the user's machine.

## Options considered

1. **Local HTTP server in Core, UI in a browser or webview.** Simple to call from TypeScript. It opens a port that any local process can reach, which then needs authentication and CSRF protection. Rejected: more attack surface for no user benefit.
2. **Embed Python in Rust (PyO3).** One process. Packaging an interpreter inside the app is fragile, a Core crash takes the window down, and it couples Rust to Python internals. Rejected.
3. **Reimplement Core in Rust or TypeScript.** Duplicates every rule and test. Rejected.
4. **Tauri shell that spawns Core as a child process and speaks JSON-RPC over stdio.** No port. Core crashes are isolated and restartable. The same protocol can serve other front ends later. Chosen.

## Decision

- **Core protocol.** `jamnik serve` reads JSON-RPC 2.0 requests, one JSON object per line on stdin, and writes responses and notifications the same way on stdout. `initialize` returns the protocol version; a client refuses a major version it does not know. Request and result shapes are Pydantic models in `jamnik.runtime`, and their JSON Schema is exported with `jamnik serve --schema`. The TypeScript types in `desktop/src/core/protocol.ts` are generated from that schema, and a test fails when the generated file is stale.
- **Long runs.** `runs.start` creates the run (worktree, checkpoint) and starts the existing `jamnik run --resume <id>` as a child process in its own process group, then returns the run id at once. Core watches the run's checkpoints and sends `run.event` notifications when a run changes phase or status. `runs.cancel` sends SIGINT to the child, which keeps the last checkpoint (the same path as Ctrl-C in a terminal). A run survives the desktop app closing and shows as interrupted or finished on the next start.
- **Rust is a supervisor, not a second Core.** The Tauri app finds the `jamnik` executable, starts `jamnik serve`, restarts it if it exits, forwards requests from the webview through one allow-listed command, and turns notifications into Tauri events. It holds no business rules. It uses the dialog plugin for the native folder picker and nothing broader.
- **UI.** React and TypeScript with Vite and Tailwind CSS. TanStack Query holds Core state. Further libraries (router, virtualized lists, Monaco, xterm.js) are added when a screen needs them, each with its reason in the commit.
- **Platforms.** macOS on Apple Silicon first. Nothing in the protocol or the shell is macOS-specific except packaging.

## Consequences

- The CLI, MCP, hook, and desktop app share one Core and one SQLite store, so a run started in the terminal appears in the app and the other way round.
- Progress is phase-level (baseline, execute, verify, fix, review, finish) because that is what Core records. Live agent output inside a turn needs the agent adapters to stream their CLI events; until then the UI shows the phase, elapsed time, and the result, and says so.
- A GUI app on macOS does not inherit the shell's `PATH`. The shell resolves `jamnik` through `JAMNIK_CORE`, known install locations, and the user's login shell, and the onboarding screen says what it found.
- Distributing the app with its own Core (no separate `uv tool install`) is a packaging task for a later release; the protocol does not change for it.
