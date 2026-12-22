# Closed beta

Before v0.1.0 is public, a small group of engineers uses JAMNIK on their own work for two weeks. The beta answers what no benchmark can: whether JAMNIK earns a place in a real week of work. It starts when the maintainer approves it. Nothing here runs automatically, and JAMNIK collects nothing.

## Who

- 5 to 10 engineers who already use Claude Code or Codex several times a week, on macOS with Apple Silicon.
- At least two who work in each of Python and TypeScript, and at least one on a repository over 50k lines.
- Each uses their own agent subscription, under their own agreement with the provider. JAMNIK does not pay for or route model usage.

## What testers get

- The `.dmg` from a manual run of the release workflow, unsigned until signing exists. Opening it needs right-click → Open, or System Settings → Privacy & Security.
- A one-page start: install the app, open a repository, trust it, run the example task, then a real one.
- A private channel to report problems. Security issues go through [SECURITY.md](../SECURITY.md).

## Scenarios

Each tester runs scenarios 1 to 4 in their first session and the rest during the two weeks. These are the [release checklist](RELEASE-CHECKLIST.md)'s real-user rows.

| # | Scenario | Passes when |
| --- | --- | --- |
| 1 | Download the app, open a repository, read the setup check | Every problem has a fix the tester could follow; no terminal needed except for what the check names |
| 2 | Trust the repository after reading what it allows | The tester can say what the trust prompt allowed |
| 3 | Delegate a small real task, read the verdict and the diff, take it | Under 10 minutes from opening the app; the change is in the working tree, uncommitted |
| 4 | Delegate a task whose first attempt fails a check | The run shows the refuted check, the fix turn, and the final verdict |
| 5 | Quit the app during a run, reopen it, resume | The run continues from its checkpoint; nothing is lost or applied twice |
| 6 | Run the same kind of task with the other agent | The spec and project memory are the same; only the agent differs |
| 7 | Rename a file a confirmed memory names | The memory is reported stale and kept from the agent |
| 8 | Drop a verified result the tester did not want | `jamnik runs stats` counts it as verified but dropped |
| 9 | Use the CLI or MCP on the same repository as the app | Runs and memory are shared |

## What we learn, and how

No telemetry. Testers share only what they choose:

- **Weekly, 3 questions:** How many tasks did you delegate? How many results did you take without changing them? When did JAMNIK get in your way?
- **At the end, `jamnik runs stats`** for one repository, pasted by the tester: runs, checks that caught the agent's work, taken, dropped, verified but dropped, tokens.
- **A 20-minute interview:** the last task you did with an agent outside JAMNIK, and why.

| Signal | Healthy | Investigate |
| --- | --- | --- |
| Testers still delegating in week 2 | at least 60% | below 40% |
| Results taken as they were | most | most dropped or changed by hand |
| Verified results dropped | rare, each with a reason | common: the verdict is not trusted |
| First real task within 10 minutes | most testers | setup questions dominate the feedback |

## Exit

The beta ends when every scenario has passed for at least three testers, every crash or data-loss report is fixed or documented in the release notes, and the maintainer has read the results. A finding that weakens a product claim changes the claim, not the finding ([ADR 0020](adr/0020-verified-delegation.md)).
