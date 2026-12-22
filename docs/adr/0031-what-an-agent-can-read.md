# 0031. What an agent can read is enforced, or said not to be

Status: accepted, 2026-12-22. Extends [ADR 0012](0012-provider-access-boundary.md) and [ADR 0029](0029-intent-decides-the-workflow.md).

## Context

An agent's shell runs as the user. With `--sandbox read-only`, Codex can write nothing and still read everything: `.env`, private keys, shell history, other projects. What it reads goes to the provider. JAMNIK documented this and recommended care, which protects nobody. A sentence in the prompt is not a control either.

Codex 0.179 has permission profiles, a documented beta feature: a list of paths with `read`, `write`, or `deny`, applied by the operating system's sandbox to every command and to Codex's own file tools. Passing `--sandbox` as well makes Codex use its older modes instead.

## Decision

1. **Codex runs under a profile that starts from nothing** (`guard.codex_profile`): the workspace, developer tools, package caches, and the git directory behind a worktree. Files named like secrets are denied by pattern. The home directory (the two folders with the user's skills aside, ADR 0037), the CLI's sign-in, other projects, and JAMNIK's store are not in the list. A session that may edit can also write to the workspace, except to `.git` and the agent configuration. This covers first turns, resumed and forked ones, compiles, and reviews.
2. **It is tested before it is relied on.** Before the first session with an installed Codex, JAMNIK runs `codex sandbox` with the same profile on files of its own: it must read the plain one, and must not read a `.env`, list the home directory, or write. An updated Codex is tested again. This calls no model.
3. **No protection, no session.** When the test fails, the run ends as `unprotected` before anything starts. `JAMNIK_AGENT_GUARD=off` accepts the risk and brings the old sandbox modes back.
4. **A wider profile cannot be passed by mistake.** `providers.check_argv` parses the profile of every launch and refuses one that lacks a secret pattern, reads the home directory, or adds a key JAMNIK does not use.
5. **Claude Code gets its documented permission rules.** Reading and editing are allowed inside the workspace only, and denied for the same file names and for credential folders in the home directory. They are rules in the CLI, not a sandbox: a program the agent runs can still open a file. JAMNIK cannot test them without a model call, and says so.
6. **Three levels, one wording** (`guard.describe`): enforced, rules, none. The CLI, `jamnik doctor`, and the app show the level before a run starts. With `--user-tools` it is always none, since the user's MCP servers run outside any sandbox.
7. **No subagents in Codex** (`--no-subagents`), as already in Claude Code. They spend tokens nobody approved, and their definitions are part of every model call: about 8,000 characters of the 55,000 in an empty session.

## Consequences

- Codex older than permission profiles does not run without the opt-out. `jamnik doctor` names the missing flag.
- The profile is a beta feature and can change. `tests/test_codex_contract.py` runs the installed Codex against a scripted server on localhost and checks what its commands can reach.
- Patterns match names. A secret in `config.yaml`, in a source file, or in the git history can be read. The patterns are broad: `.env.example` is denied too.
- `/private/tmp` stays readable on macOS, because Codex's own minimal set includes it.
- On Linux the profile relies on Codex's bubblewrap sandbox. The test before the first session runs there too; no real session has.
