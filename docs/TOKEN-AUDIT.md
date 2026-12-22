# Token audit of one question

A person asked JAMNIK whether a UI was good and what would make it better. JAMNIK reported 686,000 tokens, $1.31, 58 seconds, no changed file, and *Inconclusive*. This page explains that result from the records it left. No model was run for it. The project is private, so its files are not named.

Sources: the row in JAMNIK's call ledger, the final `result` event of Claude Code 2.1.355, and the CLI's own session log. All three give the same totals.

## Where the tokens went

| Part | Tokens | Share |
| --- | --- | --- |
| Input, not cached | 16 | 0.0% |
| Input written to the cache | 131,652 | 19.2% |
| Input read from the cache | 546,897 | 79.8% |
| Output (1,735 of it thinking) | 7,134 | 1.0% |
| **Processed in total** | **685,699** | |

| Question | Answer |
| --- | --- |
| Tokens JAMNIK's own model calls used | 0. The compile was offline. Its prompt was 4,615 characters, about 1,150 tokens by estimate |
| Model calls | 8, in one turn. No subagents, fix turns, or review |
| Largest context | 142,152 tokens |
| Counted twice? | No. The log has 46 lines for 8 messages and repeats the usage on each; adding the lines would overcount about five times. JAMNIK read the final event only, once |
| Cost | $1.3053, Claude Code's estimate at API prices. Not a bill, and not JAMNIK's figure. About 81% of it is cache writes |

## Why so many

Every model call reads the whole conversation again. The context went 19k, 20k, 27k, 60k, 131k, 138k, 141k, 142k. Two steps made it large:

- five screenshots and two files, about 32,000 tokens;
- one stylesheet of 120,000 characters read whole, with smaller files, about 70,000 tokens.

After that, each call carried it. About 18,000 tokens of every call were Claude Code's own tools and instructions and the project's agent instructions.

So the total was mostly the agent's reading. JAMNIK did not cause it, and did not help either.

## What JAMNIK did wrong

| Finding | Fix |
| --- | --- |
| The question had no question mark at its end and became a feature | Modes, chosen by rules that read sentences ([ADR 0029](adr/0029-intent-decides-the-workflow.md)) |
| A worktree and a branch for an answer. The worktree lacked the user's uncommitted files, so the answer was about older code, and shell commands aimed at the checkout were refused | Read-only modes work in the checkout |
| Checks ran on an unchanged tree, and the run ended *Inconclusive* with a take button | `answered` and `no_change`; no checks, no take |
| The answer was cut to its last 1,500 characters | Kept whole, up to 60,000 characters, and shown first |
| The prompt suggested backend tests for a question about a UI, matched through words such as "this" and "what", and listed facts the agent does not need | Function words no longer match; facts appear only when cited; a question's prompt states the question and the kind of answer |
| One number with no parts, no context size, no cause | Parts that add up, the largest context, the causes ([ADR 0030](adr/0030-token-accounting-and-run-budgets.md)) |
| The budget was compared only between turns, and looked like a plan limit | Checked at each tool result on Claude Code, and named as JAMNIK's own |

## What changed, measured without a model

| Measure | Before | After | Command |
| --- | --- | --- | --- |
| Offline spec, mean of 12 labeled requests | 324 tokens | 222 | `uv run python -m evals.compiler_eval` |
| Offline spec, mean of the prompt-size cases | 438 | 342 | `uv run python -m evals.prompt_size` |
| The question among them | 302 | 60 | same |
| Hook, per prompt (tune split) | 221 | 180 | `uv run python -m evals.hook_eval --split tune` |
| File recall, 31 benchmark tasks | 0.871 | 0.871 | `uv run python -m evals.context_eval` |

These are JAMNIK's estimates, and they are small next to what an agent reads. File recall in the compiler eval fell from 1.0 to 0.9 because its one question now lists no files; every change request in it is as before. On the hook's holdout split, 2 of 10 prompts labeled as tasks (a question and a review) now get nothing, by design.

The recorded session was replayed through the new stream reader. It gave the same 685,699 tokens, 8 calls, and a largest context of 142,152, and it named the stylesheet and the screenshots as the causes. A budget of 100,000 would have stopped that turn after 4 calls at 129,973 tokens; one of 300,000 after 6 calls at 401,332. The overshoot is the size of the call in progress.

## One real question after the changes

On 2026-12-22 one approved question went through `jamnik ask -a codex`, on this repository, with no retry ([record](../evals/results/ask-real-codex-20261222.json)).

| | |
| --- | --- |
| Question | What happens to my uncommitted files when I start a change, and can anything be left out or lost? (asked in Polish) |
| Mode, model, effort | `ask`; none requested. Codex reported no model to JAMNIK. Its own session log says `gpt-6.3-astra`, effort `low` |
| Tokens | 84,159: 10,299 new input, 73,074 from the cache, 786 output. JAMNIK's own calls: none |
| Conversation | 14.3k to 19.0k tokens over 5 model calls, by Codex's session log |
| Time, cost | 28.7 s; Codex reports no cost |
| What it did | 4 searches and partial reads, about 3.6k tokens of output. No whole file |
| Repository | `HEAD`, branches, index, status, and file contents the same before and after |
| Answer | Covered all six points written down before the run, by the author of the code, not an independent judge |

This cannot be compared with the 686k above: another model, another provider, another project, another question. It shows that the path works, not that it saves anything. The question also matched too few words of the code to get starting points, so it says nothing about those.

## What is not known

- What the same question costs now. The agent still decides what to read. The new prompt asks it to search first and read parts of large files; whether that helps needs a real run.
- Whether the budget defaults are right.
- Whether starting points, or going on from an answer's conversation, save tokens in real work.
- Follow-ups, changes from an answer, and stops ran only against scripted agent CLIs, or against the real Codex CLI with a scripted model.

## A change that goes on from an answer

Measured on 2026-12-22 with Codex, one run ([record](../evals/results/ask-implement-real-codex-20261222.json)). The change took 14 model calls and 445,202 tokens. Of these, 25,440 were new input and 1,724 output. The rest was the same conversation read again: about 32,000 tokens on every call, 14 times.

The tool output of the whole change was about 15,000 characters, and nothing was read twice. So the size of what the agent read did not make this run large. The number of calls did, multiplied by what every call carries. The first call after the fork also read about 19,000 tokens without the cache. Fewer, larger steps would be the next thing to try. That is a hypothesis from one run.
