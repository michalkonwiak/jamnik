# 0037. How much JAMNIK does is the user's choice

Status: accepted, 2026-12-22. Extends [ADR 0029](0029-intent-decides-the-workflow.md) and [ADR 0035](0035-one-conversation-from-question-to-change.md). Amends [ADR 0031](0031-what-an-agent-can-read.md), decision 1.

## Context

Every change went through a specification, a gate, checks, and fix rounds. For a one-line edit this is slower than the agent's own CLI, and nothing shows that it gives a better result: the benchmark found no difference between the arms ([OUTCOME-BENCHMARK.md](../OUTCOME-BENCHMARK.md)). A change also ended the conversation. To say "now rename it" the user had to start a new task, and the new agent read everything again. JAMNIK cannot be the place where someone works all day on those terms.

## Decision

1. **Four levels, chosen by the user.** The mode (ADR 0029) says what is wanted. The level says how much JAMNIK adds to it.

| Level | The agent gets | After a change | Model calls besides the agent's |
| --- | --- | --- | --- |
| Direct | The user's words, unaltered | Nothing. Ends as `changed`: "Changed, not checked" | None |
| Enhance | The words, where to look, the project's rules | The project's checks, no fix round | None |
| Spec | The specification the user approved | Checks and fix rounds | The compile, if a model was chosen for it; the deep review at high risk |
| Autopilot | As Spec | As Spec, more fix rounds, a model review | As Spec |

2. **The app starts at Enhance, the CLI at Spec.** The CLI keeps what its users have. `jamnik run --as direct|enhance|spec` chooses.
3. **The two light levels never call a model of their own.** They compile offline, whatever the settings say, and a refuted check waits for the user. "Have it fixed" is one more agent turn, and the user starts it.
4. **Less help is not less isolation.** Trust, the worktree, the agent guard, budgets, and the take step apply at every level.
5. **An unchecked change says so.** `changed` is never shown as success. Checks run on request (`runs.check`) and call no model.
6. **A change can be talked about.** `runs.reply` works on a finished change, in the same worktree and session. A message that changes no file leaves the verdict standing. One that does gets a new verdict, or none at Direct. After take or drop the worktree is gone, so the next message starts a new run on that basis.
7. **A refuted change can be taken**, after a warning that names the problem. The code belongs to the user, and the check can be wrong.
8. **Skills stay the agent CLI's.** JAMNIK lists what the CLI finds by itself and completes the name after `$`; it has no format of its own. Codex names the user's skills to the model even without the user's configuration, while the guard kept their files closed. The guard now lets it read the two skill folders. Files in them that are named like secrets stay denied.
9. **Pictures go to an agent whose CLI takes them.** That is Codex (`--image`). For Claude Code the app says that JAMNIK cannot send them yet.

## Consequences

- With less help, more depends on the model and on how the request is written. Whether Enhance is better than Direct is a hypothesis. No run measures it yet.
- `runs.reply` rewinds JAMNIK's own commit on the run's branch before the next turn. The user's branches are never touched.
- Anything in a skill folder that is not named like a secret can now reach the provider.
- Checked with fake agents, and for skills and pictures with Codex CLI 0.179.0 and a scripted model. No real session has used a level, a picture, or a further message on a change.
