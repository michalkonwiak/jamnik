# Changelog

All notable changes to JAMNIK are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). Until 1.0, minor versions may change the CLI and the Core protocol; the protocol carries its own version (`PROTOCOL` in `src/jamnik/runtime.py`).

## [Unreleased]

### Added

- Desktop app for macOS (Tauri and React): projects, setup checks, offline compile with the spec and agent prompt, headless runs with live phases, verdicts, the diff, failure explanations with Retry, and cancel, resume, take, and drop. Command menu (`⌘K`), light and dark themes.
- `jamnik serve`: the Core protocol, JSON-RPC 2.0 over stdio, with generated TypeScript types (`--typescript`) and JSON Schema (`--schema`).
- Protocol methods `runs.resume` and `runs.diff`; runs report `failure` (limit, auth, missing, timeout, other) and `intent`.
- `jamnik --version`.
- Brand: the dachshund-check mark, wordmark, app icon, and generator (`assets/brand/build.py`).
- Open-source project files: contributing guide, code of conduct, issue and pull request templates, security disclosure process, release workflow.

### Changed

- A missing agent CLI now fails a run with an explanation instead of crashing the run's process.
- `jamnik doctor` shows paths under your home directory as `~/...`.
- The command-line reference moved from the README to `docs/CLI.md`.

## 0.1.0 (unreleased)

The first version: the grounded task compiler (offline by default, Claude Code or Codex optional), `verify` with confirmed, refuted, and inconclusive verdicts, headless runs in git worktrees with fix rounds, review, budgets, checkpoints, and resume, the Claude Code hook, the MCP server, memory with audit and revert, and `jamnik doctor`.
