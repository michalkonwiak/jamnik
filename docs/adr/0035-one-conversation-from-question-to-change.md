# 0035. A change can go on from the conversation that found it

Status: accepted, 2026-12-22. Extends [ADR 0029](0029-intent-decides-the-workflow.md). A change can go on too since [ADR 0037](0037-how-much-jamnik-does-is-the-users-choice.md). Settles the App Server question of [ADR 0016](0016-provider-adapters.md), decision 5.

## Context

"Make these changes" pasted the answer into a new request. The new agent read the same files again to get back to where the first one had been. Follow-ups could not change what they asked for, and a first turn that was cut off started from nothing.

## Decision

1. **The step from an answer to a change is always the user's.** A follow-up may switch between ask, investigate, plan, and review. A change is a new run, with its own worktree, budget, checks, and decision to take or drop.
2. **The change goes on from the conversation where the CLI can fork one.** `codex exec fork` starts a new session with everything the first one read, in the new worktree and with the new run's permissions. The answered run stays as it was and can still be asked.
3. **Otherwise it gets the answer's text**, up to 16,000 characters: with another agent, with other tools, when the user asks for it (`--no-carry`), or when the conversation is above about 100k tokens. A long conversation is read again on every call, so past some size starting fresh is cheaper. 100k is judgment.
4. **The files and functions the answer names come first** in the compile, and the agent is told which files changed since (ADR 0032).
5. **The session is on record as soon as the CLI names it.** A turn that is cut off, the first one included, goes on in its session.
6. **What the agent did is recorded as it happens:** each command or file with the size of its output and whether it failed. The app shows that list and the messages the CLI has sent. JAMNIK does not invent progress a CLI does not report.
7. **Agent turns stay on `codex exec`.** The Codex App Server would add text as it is written, tokens during a turn, and a clean interrupt. Its documentation says that App Server sign-in "has never been permitted for commercial or hosted services", and recommends that local and open-source applications move to Sign in with ChatGPT (`docs/PROVIDER-COMPLIANCE.md`, P-09). Building the core of JAMNIK on it would be wrong now.

## Consequences

- With Codex, a message appears when it is complete and tokens when the turn ends.
- `can_fork` is false for Claude Code. Its CLI documents forking, but that path has not been run here, so it is not offered.
- Forking was checked with Codex CLI 0.179.0 and a scripted model: the history arrives, the copy can be edited, the original cannot. Whether it saves tokens in real work is a hypothesis. It trades a longer conversation for less exploration, and only real runs can show which wins.
