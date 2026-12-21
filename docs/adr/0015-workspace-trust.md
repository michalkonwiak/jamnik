# 0015. Workspace trust: nothing from a repository runs until the user trusts it

Status: accepted, 2026-12-21

## Context

Two JAMNIK operations execute code from the repository: verification runs its check commands, and a headless run starts an agent CLI in a worktree of it. Before this decision, adding a repository was the only gate, and the documents said that adding one meant trusting it (ADR 0012, P-12). Nothing enforced it, and three gaps were open:

- Claude Code runs a project's hooks during `claude -p`, even in folders the user never trusted, unless `--bare` is passed, and `--bare` drops subscription sign-in.
- An agent could write a hook or a new `check:` target into its worktree. The next agent turn would load the hook, and JAMNIK's own verification would run the target outside the agent's sandbox.
- A repository that was safe when added could change after a pull.

Claude Code and Codex each have a trust prompt for interactive use. Neither covers JAMNIK's own check commands, and JAMNIK cannot rely on how either CLI treats a new worktree path.

## Decision

1. JAMNIK keeps a trust record per origin repository: the check commands found at the time, and a SHA-256 hash over every file under `.claude/` and `.codex/` and over `.mcp.json`. Whole directories count, so new agent file types are covered without a code change.
2. `trust.require` runs before every check command, before every agent turn, when a run starts, and when the Core starts or resumes a run. It refuses an untrusted repository, a changed one, a check command that was not trusted, and a worktree whose agent configuration differs from the trusted one.
3. A refused run ends `failed` with the failure kind `untrusted`. The CLI exits 3, and the Core returns error `-32001`.
4. The user grants trust after seeing what the repository can run, through `jamnik trust` (default answer no) or the desktop app. Trust is refused for repositories owned by another user, and it can be revoked.
5. Supporting controls, in the same change:
   - JAMNIK's git calls disable hooks, fsmonitor, external diff, and textconv;
   - Claude Code agents get deny rules for edits to agent and git configuration;
   - provider CLIs start only through `providers.launch`, which refuses flags that bypass permissions, sandboxes, or hook trust, and settings or trust overrides.
6. Reading a repository and compiling a spec need no trust, because they execute none of its code.

## Consequences

- A fresh clone cannot run anything through JAMNIK until the user trusts it, and the user sees the hooks, permissions, MCP servers, and check commands first.
- Editing anything under `.claude/` or `.codex/` (including `settings.local.json`, which Claude Code writes when the user approves a tool) asks for trust again. This is deliberate: those files can run code.
- An agent that writes agent configuration into its worktree fails its run instead of gaining a hook. The diff still shows what it wrote.
- Remaining risk, recorded in `docs/SECURITY-MODEL.md`: trusted hooks still run with the user's permissions, and trusted check commands run code the agent may have changed, outside the agent's sandbox, without provider credential variables. Sandboxing verification is future work.
- The protocol version is now 1.1 (`trust.show`, `trust.grant`, `trust.revoke`, and `Project.trust`).
