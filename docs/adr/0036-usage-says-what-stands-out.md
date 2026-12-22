# 0036. Observations about usage are rules over the record

Status: accepted, 2026-12-22. Extends [ADR 0025](0025-model-choice-and-call-ledger.md) and [ADR 0030](0030-token-accounting-and-run-budgets.md).

## Context

Usage added tokens up by period, model, and task. It did not say which runs stood out, what had filled their conversations, or what the tokens had bought. A model could write such a summary, at the cost of more tokens and with claims nobody could check.

## Decision

`usage.insights` derives seven observations from the ledger and the runs. No model takes part.

| Observation | Rule | Needs |
| --- | --- | --- |
| Costly runs | At least three times the median of the same mode and agent, and at least 100k tokens | 5 runs of that kind |
| No result | Tokens of runs that failed or stopped at a limit | 100k tokens |
| Fix turns that got nowhere | Runs JAMNIK ended because the turn left the files, or the failing output, as they were | One such run |
| Repeated content | Equal output, by digest, more than once in one run | A list of what the agent did; 5k tokens |
| Largest outputs | The three largest single outputs, and their share | The same |
| Cache | Cached share of input per agent CLI; later turns with more new input than cached | A CLI that reports both |
| JAMNIK's own calls | Compiles and reviews against everything | Any call |

1. **Each names the runs it rests on** and says which record it comes from and what that cannot tell.
2. **A figure worked out from sizes says "about"** (four characters a token). Reported figures do not.
3. **An observation without enough data does not appear.** The report says how many runs have a list of what the agent did; older runs do not.
4. **Advice appears only where JAMNIK has something that acts on it.**

## Consequences

- "Repeated" means equal content, not wasted content. An agent that shortened its conversation may need a file again.
- What JAMNIK adds to an agent's prompt is part of the agent's input and cannot be split off in the ledger. `evals/prompt_size.py` measures it separately (a mean of 307 estimated tokens on the benchmark's tasks).
- The thresholds are judgment.
