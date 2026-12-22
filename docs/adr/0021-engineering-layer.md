# 0021. Enforce what code can decide, and stop turns that cannot help

Status: accepted, 2026-12-22. Tests-intact amended by ADR 0022: judged by running the old tests, not by names.

## Context

ADR 0020 made verified delegation the product. A verdict that reads only the repository's checks has two gaps:

1. **Green is easy to fake.** An agent can make the suite pass by deleting or skipping the test that failed. It can also pass while it breaks a rule the tests do not encode: it edits a migration, imports the web layer into the domain, or rewrites half the repository for a one-line fix. Before this change JAMNIK refuted none of these. The only scope rule came from the request text (`Scope`, CONTRACTS Verification 4).
2. **Fix turns are not free.** The loop resumed the agent up to `--max-rounds` times whenever a check stayed refuted, even when the previous turn changed nothing. In the `withhold` benchmark scenario a fake agent that never fixes anything cost three agent calls.

The owner asked for six hypotheses to be audited before any of them was built. Each was judged on the problem it solves, whether it beats what exists, and whether the value pays for its complexity. The rule from AGENTS.md applies: put a rule in code when code can decide it, and use a model only for judgment.

## Decision

| Hypothesis | Decision | Why |
| --- | --- | --- |
| Engineering policy engine | **Built** (`rules.py`, `jamnik.toml`) | Protected paths, approvals, import boundaries, size limits, and required gates can all be decided from the diff and git. A model adds nothing to them and could be talked out of them. |
| Semantic change verification | **Deterministic part built**: `Tests-intact` on by default, new imports only, size. **Model judgment of intent deferred.** | Test tampering is the common way a "green" result is wrong, and code can detect it. A model-judged intent check costs a call per run, can be wrong in both directions, and has no measurement behind it. It needs a diagnostic benchmark scenario first (`evals/diagnostic/`). |
| Intelligent recovery | **Built**: no-progress stop | A turn that changed nothing, or left the same checks failing with the same output, has shown it cannot fix the problem. Stopping saves the call and is decided by code. Retrying with a different strategy is deferred until runs show which failures a second turn does fix (`jamnik runs stats`). |
| Adaptive execution | **Exists in part; lazy baseline and levels done in ADR 0024** | The workflow already scales with risk (`policy.workflow`): a typo gets no plan, no review, and the same checks; a high-risk task gets a plan, rollback, and one review. The open cost is the baseline check run on every task. Skipping it is worth doing only if check time dominates, and no run data says it does. |
| Adaptive context engineering | **Deferred** | The compiler already cites only the files and sections it grounds. No measurement shows that agents fail for lack of context or waste tokens on too much of it. Building context selection before that would be tuning without a target. |
| Evidence-based learning | **Deferred** | Memory already keeps only facts the user confirmed and marks them stale when what they name disappears. Learning from rejected runs needs a history of take and drop decisions with reasons, which the beta will produce (`runs stats` counts drops of verified results). |

Rules:

1. Rules are read from `jamnik.toml` in the origin repository, never from the run's worktree. The file is part of the workspace trust hash (`trust.AGENT_CONFIG`). An agent that writes it ends its run `failed` as `untrusted`, the same as one that plants a hook.
2. A violation an agent can fix (`Rules-protected`, `Rules-boundary`, `Rules-size`, `Tests-intact`) is `refuted` and goes back to the agent as a fix turn with the rule and the offending paths. One that needs a person (`Rules-approve`, `Rules-gates`, an unreadable file) is `inconclusive`: no fix turn, and the run cannot end `verified`.
3. Only new violations count. An import or a skipped test that was there at HEAD is not the agent's doing.
4. `Tests-intact` is exempt when the request asks to remove or skip tests. The exemption is a word match, so it can be too generous. It errs toward letting the user's stated intent through.
5. The no-progress stop applies only after a fix turn. Output is compared after removing timings, hex addresses, and paths under the temporary directory (fresh for every sandboxed check), so a changed duration or temp path does not count as progress.

## Consequences

- An agent can no longer turn a run `verified` by deleting the failing test. `tests/test_rules.py` shows that a fake agent which removes a test gets it back as a fix turn naming the test.
- A repository without `jamnik.toml` gets `Tests-intact` and nothing else. Every other rule is opt-in, so existing users see no new refusals beyond that one.
- The benchmark's `withhold` scenario now costs two agent calls instead of three (`tests/test_bench.py`).
- These checks have been tested only against fake agents. Whether real agents trip them, and whether they catch real mistakes, is open. The diagnostic set in `evals/diagnostic/` describes the scenarios, and the pilot in `docs/VALIDATION.md` waits for the owner's approval.
- New diagnostic finding ids: `Rules-protected`, `Rules-approve`, `Rules-boundary`, `Rules-size`, `Rules-gates`, `Rules`, `Tests-intact` (CONTRACTS Verification 6). They are verification findings, not compiler diagnostics, so they take no `J` code.
