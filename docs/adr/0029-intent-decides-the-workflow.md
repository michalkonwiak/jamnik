# 0029. The request's intent decides the workflow

Status: accepted, 2026-12-22

## Context

JAMNIK sent every request through one workflow: spec, worktree, branch, agent, checks, verdict. A real run showed what that does to a question. "Is this UI good? If not, what can I do…" became a feature. The agent answered it well and changed nothing. JAMNIK then ran the checks on an unchanged tree, reported *Inconclusive*, offered to take a change that did not exist, and cut the answer to its last 1,500 characters. The worktree also hid the user's uncommitted files, so the answer was about an older version of the UI. The [audit](../TOKEN-AUDIT.md) has the numbers.

## Decision

1. **A `TaskSpec` has a mode**, settled before anything else runs:

| Mode | Works in | Agent may | Ends as | Checks |
| --- | --- | --- | --- | --- |
| `ask`, `investigate`, `plan`, `review` | The checkout, uncommitted files included | Read | `answered` | None |
| `implement` | A worktree on its own branch | Edit | A verdict | The project's, and the behavior delta |
| `verify` | The checkout | No agent | A verdict | The project's, once |
| `autopilot` | As `implement` | Edit | A verdict | As `implement`, plus the model review and more fix rounds |

2. **Rules choose the mode, not a model** (`intent.py`). They read sentences in English and Polish: "review the parser" asks for a review, "add a review step" for a change. When nothing decides, the request is a change, and the reason says it was the default. A model call to classify would cost more than most mistakes here, because the choice is visible and one click or `--mode` changes it.
3. **An answer is a result.** `answered` is a good ending. A follow-up goes to the same agent session. An answer or a plan can become the request of a change.
4. **A change run that changes nothing** ends as `no_change`. Its worktree and branch are removed, and no check runs.
5. **A take needs a change.** Core refuses it without one and the app does not show it.
6. **A question compiles offline**, even when a model compile is set, and its prompt holds the request, the kind of answer wanted, and up to five starting points.
7. **The Claude Code hook stays silent** for questions, reviews, and plans. The agent has the question already.

## Consequences

- A read-only agent works in the user's checkout, where ignored files such as `.env` exist. What holds it back differs by CLI ([SECURITY-MODEL.md](../SECURITY-MODEL.md#read-only-runs-in-the-checkout)).
- The rules will misread some requests. A change read as a question costs one answer and changes nothing. A question read as a change costs a worktree and ends as `no_change` with the answer shown.
- A repository fact now reaches the prompt only when a requirement cites it. The commands are in the Definition of Done, so listing them twice told the agent nothing.
- Specs stored before this decision get their mode from their kind.
