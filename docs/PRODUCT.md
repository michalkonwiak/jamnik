# Product

## Who it is for

Software engineers and tech leads who work with coding agents such as Claude Code and Codex every day, across several repositories, and who write requests in English or in their own language.

## The problem

Coding agents do what the prompt says, and a typed-in-a-hurry prompt says less than the engineer means. The gap shows up late: the agent edits the wrong file, guesses a business rule, skips the test command, or reports "done" with nothing to show. Writing a full spec by hand closes the gap but costs the time the agent was supposed to save.

## What JAMNIK does

JAMNIK turns the short prompt into the spec the engineer would have written, using the repository as its source of facts, and it shows where each line came from. It is a compiler in front of the agent, not another agent.

The product promises:

1. Your words stay the source of truth. The raw request opens every spec, verbatim.
2. Nothing is invented silently. A requirement quotes you or cites a repository fact. Everything else is a visible assumption or a question.
3. Process is predictable. The same kind of task at the same risk gets the same workflow and Definition of Done.
4. Small requests stay small. The offline path makes no model call, and the model path is told that a small request gets a small spec.
5. It meets you where you work: a CLI, a Claude Code hook, and specs rendered for Claude or Codex.

## Working modes

| Mode | Status | How |
| --- | --- | --- |
| Compile | Shipped | `jamnik compile` (offline by default), the hook, or MCP `compile`; `-b` or the `jj ` prefix for a model compile |
| Execute | Shipped (hand-off) | `jamnik run` compiles, shows the spec, and starts `claude` or `codex` with it |
| Investigate, Review | Shipped as task kinds | The compiler classifies the request, and `policy.py` gives read-only kinds a no-edit workflow |
| Plan | Shipped for high risk | High-risk specs require a plan with a rollback path and a stop for approval |
| Verify | Shipped | `jamnik verify` or MCP `verify` runs the spec's checks and records evidence |
| Autopilot | Built; first turn and session resume verified in real Codex and Claude Code sessions, review in one real Codex session | `jamnik run --headless`: worktree, verify, fix rounds in the same session, review for high risk, caps, resume |
| Learn | Built | `jamnik memory`: answers become candidates, confirmed facts reach compiles, every change is revertible |

## Non-goals

- A GUI. The terminal and the agent's own UI cover the need.
- Hosting models or holding API keys. JAMNIK uses the CLIs you are signed in to.
- Replacing the agent's judgment during execution. JAMNIK shapes the input and, from M2, checks the output.

## How we know it works

A feature is done when it has a test that fails without it, a measured result where one applies, and a line in these docs that matches the code. Product success is measured in M1. The metrics are first-pass success on hidden tests, regressions, user interventions, tokens, cost, and time to a verified result, compared against raw prompts and pstack.
