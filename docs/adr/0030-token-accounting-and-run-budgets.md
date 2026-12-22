# 0030. Token parts that add up, and a budget that is only JAMNIK's

Status: accepted, 2026-12-22. Extends [ADR 0025](0025-model-choice-and-call-ledger.md). Decision 4 replaced by [ADR 0034](0034-budgets-from-the-task-and-the-record.md): the figure is proposed per run.

## Context

A run showed "686k tokens" next to a budget. The number was right and still misled: it reads like the size of what the agent took in, and the budget reads like the limit of a plan. The largest conversation in that run was 142k tokens. The rest was the same conversation read again from the cache on each of eight model calls. Nothing said so, and nothing named what had made the conversation large. The budget was compared only between turns, so one long turn could pass it unseen.

## Decision

1. **One total, split into parts that add up:** new input (cache writes included), input read again from the cache, output. Thinking is a share of the output, not a fourth part.
2. **Context size is a different figure:** the largest input of one model call. It is null when the CLI does not report calls one by one, as with Codex.
3. **Claude Code is read as a stream.** A streamed message repeats its usage on every line, so calls count once per message id. The totals come only from the final `result` event. The stream is used for progress, the size of each call, and the budget. When a turn is cut off before its `result`, the sum of the calls seen stands in for it.
4. **The budget is the run's.** Each mode has a default, from 600k tokens for `ask` to 4M for `autopilot`. The CLI and the app call it JAMNIK's own stop. Plan limits appear only in Usage, only as the provider reports them.
5. **It holds inside a turn where the CLI allows it.** Claude Code turns stop at the next tool result past the budget and keep what was written so far. Codex reports tokens when a turn ends, so there it holds between turns, and the app says so.
6. **Continuing is explicit** and gives the run the same budget again in the same session.
7. **Causes come from the record.** Above 100k tokens a run names the largest steps: what was read, and about how much it added. No model writes that text.
8. **Cost stays the CLI's estimate at API prices.** JAMNIK keeps no price list.

**Amended 2026-12-22.** Codex, like Claude Code, reports the whole session at the end of a resumed turn. JAMNIK took it for the turn alone, so follow-ups and fix turns with Codex counted the earlier turns again. It now subtracts the last report (checked against Codex CLI 0.179.0). Totals recorded before this for Codex runs with more than one turn are too high.

## Consequences

- The defaults are judgment. One real question (686k) and two real bugfixes (141k and 155k) are the only runs behind them. They should move when the ledger has more.
- The default for `ask` would have let the audited question finish: it stood at about 540k tokens before the call that wrote the answer. The budget is checked at tool results, so a turn already writing its reply finishes it and can end above the budget.
- `--max-budget-usd` is passed to Claude Code when a cost cap is set. How it counts in a resumed session has not been checked.
