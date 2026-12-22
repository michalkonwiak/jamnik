# Product

## In one sentence

JAMNIK lets you hand a task to the coding agent you already use and get back a change whose "done" was decided by your repository's own checks, not by the agent: in its own worktree, with the evidence, resumable, and kept out of your branch until you take it ([ADR 0020](adr/0020-verified-delegation.md)).

## Who it is for

Software engineers who already delegate work to Claude Code or Codex and now spend their attention checking it: rerunning tests, reading diffs for collateral changes, and keeping half-finished agent edits away from their own work.

## A critical review (2026-12-22)

The questions every user will ask, answered from evidence, including where the answer is not in JAMNIK's favour.

**Why install JAMNIK instead of using the agent directly?** For what an agent cannot do for itself by construction:
- The process that judges the work is not the process that did it.
- Your working tree stays untouched until you decide.
- Failures that existed before the change are told apart from new ones.
- The checks run under trust and a sandbox.
- An interrupted run continues from its checkpoint.
- The same spec, evidence, and memory carry across both agents.

Agents also run tests. But the agent decides when to stop and what to report, and nothing outside it holds the result back.

**Which real problems does it solve?**
- A "done" that nobody checked.
- Agent edits mixed into your uncommitted work.
- Blaming the agent for a test that was already red.
- Project facts that went stale but still reach the agent.
- Repository commands running with your full permissions.
- Losing the task's context when you switch from one agent to the other.

**What do a skill, an MCP server, or AGENTS.md not solve?** Each is input that the agent may follow, ignore, or never call. None runs after the agent decides it is done, none can withhold a commit, none confines the agent's test run, and none notices that a fact it states is no longer true. A skill can ask the agent to run the tests; it cannot make the agent's claim depend on them.

**Will someone still use it after a week?** Unproven. The bet is that a trustworthy verdict and one-step take or drop replace a review routine the engineer repeats many times a week. The closed beta measures it ([BETA.md](BETA.md)): runs per week per user, the share of results taken, and verified results that were still dropped.

**Does it lower cognitive load?** It does when the verdict is right and the spec stays short. It raises load when the compiler asks questions. In the benchmark pilots, questions lowered JAMNIK's first-pass rate to 0.5 to 0.83 against 1.0 without it. Headless runs no longer stop on questions: the agent settles each and names its choice.

**Is the extra layer worth its overhead?** Not proven yet. On the benchmark tasks so far, it is overhead without measured benefit:
- Every arm passed the hidden tests, and none of 249 trials reported a false done, so there was nothing to catch.
- Model compile added 63.6k tokens and 33.6 s per task on Codex.

The benefit, if it exists, has to show on harder tasks where agents fail. [VALIDATION.md](VALIDATION.md) is the plan to find out, including how to report a negative result.

## What stays, what changes

Each capability judged by evidence, value, cost, and risk. "Core" means the product does not exist without it.

| Capability | Evidence today | Decision |
| --- | --- | --- |
| Evidence-based verification: headless loop, verdicts, take or drop | Tested on fakes; 4 real sessions (first turn, fix turn, resume, review); never benchmarked against raw | **Core.** Benchmark it first (`jamnik-loop` arm) |
| Deterministic quality gates: Definition of Done, scope checks, project rules (`jamnik.toml`, `Tests-intact`), workspace trust, check sandbox, verified tree | Tested, with mutation checks; decoys: 2 of 6 suite-passing wrong solutions refused, both by project rules (ADR 0021) | **Core.** Rules live in code, not in prompts |
| Recoverable execution: checkpoints, resume, interrupted-run detection | Tested on fakes; real resume on both CLIs | Keep. Verify recovery after quitting the app in the beta |
| Intent compiler, offline | File recall 0.88 (in-sample); spec about 300 tokens; questions cost first passes | **Narrow it** to what verification needs: criteria, scope, pointers. Headless runs settle questions instead of stopping |
| Model compile (`-b`, the `jj ` prefix) | +63.6k tokens and +33.6 s per task, no gain | **Experimental, opt-in.** Removed if the hard-task benchmark shows no gain |
| Claude Code hook | About 220 tokens per prompt after the follow-up gate; no outcome data | Opt-in only, not part of onboarding |
| Context intelligence: ranking, doc facts, test map | Offline recall measured on fixtures only | Keep as support. Measure on large repositories before investing more |
| Persistent project intelligence: memory, sources, staleness | Tested; no usage data | Keep. Staleness is the differentiator; measure use in the beta |
| Provider independence | Specs render per agent; memory and evidence are agent-neutral; a run cannot switch agent | Keep. Retrying a failed run with the other agent is a small next step |
| Context and cost optimization | Overhead measured; savings not shown | **Report, do not claim.** `jamnik runs stats` shows each user their cost; claims wait for data |
| Human in the loop: trust prompt, take or drop, verdict review | Tested | Keep. Notifications when a run needs you belong to the desktop track |
| Intelligent recovery | A fix turn that changes nothing or repeats the same failure ends the run (tested on fakes) | Keep. Smarter retries wait for `runs stats` data on which failures a second turn fixes |
| Continuous learning | Answers become memory candidates; nothing learns automatically | Defer automatic learning. Only facts the user confirmed are used |
| Parallel attempts | None | Not before the benchmark shows a task class that gains |

| Finishing the task: commit, push, pull request, CI and review state in the app (ADR 0026, 0027) | Tested on real git with a remote on disk and on a fake `gh`; no real GitHub session | Keep it to the path from a taken run to a merge. Not a git client, and JAMNIK does not merge |
| Modes by intent: an answer for a question, a worktree only for a change (ADR 0029) | Router checked on labeled requests; runs on fakes; one real misrouted run behind it | **Core.** A tool that adds a workflow to a question costs more than it gives |
| Keeping agents away from secrets (ADR 0031) | Codex: checked with the real CLI and a scripted model. Claude Code: rests on its documentation | **Core.** Say plainly which of the two applies |
| Working from the user's own code state (ADR 0032) | Tested on real git with fake agents | **Core.** |
| Starting points by function (ADR 0033) | Names more of the right code in fewer tokens on 20 real pull requests, without a model | Keep. That agents then explore less is a **hypothesis** |
| A change that goes on from its answer (ADR 0035) | Works in the real Codex CLI with a scripted model | Keep. That it saves tokens or gives better changes is a **hypothesis**; it also makes conversations longer |
| Proposed budgets (ADR 0034) and usage observations (ADR 0036) | Tested; the figures are judgment until there is a record | Keep. That they lower cost is a **hypothesis** |
| Model choice per role and the usage ledger (ADR 0025) | Tested on fakes and with the real CLIs' read-only answers | Keep. The ledger is what makes "worth its cost" answerable per user |

## Promises

1. The repository decides "done". A run is `verified` only when every repository check passed. The agent's report never sets the status.
2. Your tree is yours. Nothing reaches your working tree or branch until you take it.
3. Nothing is invented silently. A requirement quotes you or cites a repository fact; anything else is a visible assumption.
4. Nothing from a repository runs until you trust it, and checks run confined where the OS allows it. Where it does not, JAMNIK says so.
5. You see the cost. Tokens, time, and fix turns are recorded per run and summed by `jamnik runs stats`.
6. Nothing is published without your click. A push, a pull request, and a comment show their target and exact text first.
7. No account, no server, no telemetry. Agents run through the CLIs you are signed in to.

## Working modes

| Mode | How |
| --- | --- |
| Ask, investigate, plan, review | Desktop app, or `jamnik ask`: one agent turn in your checkout, an answer, nothing changed |
| Delegate (the main path) | Desktop app, or `jamnik run --headless`: worktree, checks before and after, fix turns, verdict, take or drop |
| Verify your own change | `jamnik verify` or MCP `verify`: the same checks and verdicts on your working tree |
| Hand-off | `jamnik run`: compile, then open the agent interactively with the spec |
| Compile only | `jamnik compile`, MCP `compile`, or the opt-in hook |
| Learn | `jamnik memory`: confirmed facts with sources, staleness, and revert |

## Non-goals

- A full git client or a replacement for GitHub. Conflicts, history rewriting, and merging stay where they are.
- Another coding agent, or competing with agents on capability. JAMNIK works with the agents you already use.
- Hosting models or holding credentials.
- A prompt library. Rules that can be checked go into code.
- Features without a measured or clearly observable benefit.

## How we know it works

[VALIDATION.md](VALIDATION.md) defines the claims, the metrics, the arms, and the protocol. A capability stays on the list above only if evidence supports it. Negative results are published in [OUTCOME-BENCHMARK.md](OUTCOME-BENCHMARK.md) with their causes.
