# 0033. Starting points are functions with line ranges, found without an index

Status: accepted, 2026-12-22. Extends [ADR 0004](0004-context-as-pointers-within-a-budget.md) and [ADR 0007](0007-token-efficiency-offline-first.md).

## Context

A prompt listed up to six files and the first twelve symbols of each, whatever the request was about. Files were ranked by their path and symbol names. On the benchmark's small repositories that found 87% of the files to change. On 20 real pull requests of two larger projects (`evals/real/tasks.json`) it found 48% of them, and 37% of the functions, in about 870 tokens. Nothing had measured that before.

The options were a semantic index (embeddings), a graph of references, or a better lexical search. Embeddings need a model, a download, and an index to keep fresh.

## Decision

1. **The unit of search is a function, a method, or a class header**, with its body, ranked by BM25 (`locate.find`). Python is split with its parser, other languages at their symbols.
2. **The prompt names the matching functions with their line ranges**, so an agent can read a range and a wrong guess costs one line.
3. **Nothing is indexed ahead or stored.** Only files that hold a word of the request are taken apart: 0.14 s on JAMNIK's own 506 files.
4. **Tests are ranked only when the request is about tests.** For a change, the tests of the best files are added as before.
5. **A question gets starting points when at least two of its words meet in one place.** They are offered, not required.
6. **No embeddings, no reference graph.** Neither has evidence here yet. `evals/pointer_eval.py` is the place to bring it.

The ranking was chosen on 74 other pull requests of the same two projects, then measured once on the 20.

| Measured without a model | Before | After | Command |
| --- | --- | --- | --- |
| Files found, 20 real pull requests | 0.48 | 0.81 | `uv run python -m evals.pointer_eval` |
| Functions found, same | 0.37 | 0.54 | same |
| Tokens of the list, same | 869 | 462 | same |
| Files found, 31 benchmark tasks | 0.871 | 0.919 | `uv run python -m evals.context_eval` |
| Mean prompt, same tasks | 342 | 307 | `uv run python -m evals.prompt_size` |

## Consequences

- These numbers say the list points at the right code more often and is shorter. Whether an agent then reads less or answers better is a hypothesis: it needs runs with a model.
- Both projects are Python. Other languages are split by a pattern and were not measured.
- A model compile still gets its repository map from the older file ranking. Changing it changes a model's input, which needs a model eval.
- Requests that share no word with the code still find nothing.

## Amendment, 2026-12-22: what else makes a context good, and calls

Whether the right file is in the list is one question of several. `evals/pointer_eval.py` now also asks whether nothing is left to look for, how much of the changed code lies in the listed ranges, whether the functions the fix depends on are listed, how much of the listed code is in neither, and what reading it costs. On the 20 pull requests:

| Measured without a model | Before | With calls |
| --- | --- | --- |
| Files the fix changed | 0.81 | 0.82 |
| Functions it changed | 0.54 | 0.55 |
| All of them, so nothing is left to look for | 0.40 | 0.40 |
| Changed lines inside a listed range | 0.53 | 0.53 |
| Project functions the fix calls | 0.11 | 0.28 |
| Listed lines that are in neither | 0.71 | 0.73 |
| Tokens of the list, median | 462 | 546 |
| Tokens to read the listed ranges, median | 3,074 | 3,989 |
| Tokens to read the listed files instead, median | 50,216 | 58,100 |
| Time to make it, median | 256 ms | 271 ms |

The gap was in what the changed code depends on. So the list now ends with up to four functions or classes of the project that its six best functions call (`locate.called`). They are found by name in the text at the moment of the request; a name defined twice is left out. They are marked as called, and they do not count toward the risk of the task.

Tried on the 74 other pull requests (`--dev`) and not taken:

- More calls (8, from 14 functions): 0.47 instead of 0.37 of what a fix depends on, for 33 more tokens, but five of six entries are then not needed.
- Dropping functions that score under a quarter, 0.4, or 0.55 of the best one: less to read, and in each case fewer of the functions to change.

This is a reference graph of one step, made on demand, which decision 6 left open for evidence. It stays without an index and without embeddings.

What this does not show: that the agent reads less or writes better code. In 60% of the tasks it still has to look for a place to change. Both need runs with a model.
