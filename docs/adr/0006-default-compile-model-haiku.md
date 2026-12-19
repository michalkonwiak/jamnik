# 6. Default compile model is Claude Haiku

Status: accepted, 2026-12-19

## Context

The compiler eval on 12 cases (docs/TESTING.md) gave Haiku and Sonnet the same kind accuracy and file recall (both 1.00). Haiku had higher question recall (0.83 versus 0.67) and cost $0.022 for all 12 cases versus $0.192.

## Decision

`backends.DEFAULT_MODELS` sets `haiku` for the Claude backend. `--model` or `JAMNIK_MODEL` overrides it.

## Consequences

- A compile costs about $0.002.
- The sample is small. Revisit when the adversarial set and M1 exist.
