# 5. The hook compiles offline by default and calls a model only on `jj `

Status: accepted, 2026-12-19

## Context

Compiling every prompt with a model adds 6 to 17 s (measured in the compiler eval) and a cost to every turn, including follow-ups such as "now rename it". The offline compile takes under half a second and finds the right files for most English requests, but it misses on Polish requests against English code (file recall 0.60 versus 1.00 with a model).

## Decision

The hook always runs the offline compile, with a 1,200-token budget. A prompt that starts with `jj ` gets the full model compile. Prompts under three terms, slash commands, and prompts already compiled by JAMNIK pass through.

## Consequences

- Every substantive prompt gets commands, risk, workflow, and a Definition of Done at no model cost.
- The user decides when a request deserves a model compile. If M1 shows that model compiles pay for themselves on most prompts, the default flips.
