# 6. Default compile model is Claude Sonnet

Status: accepted, 2026-12-19. The default backend is now offline (ADR 0007); Sonnet remains the default model when `-b claude` is chosen.

## Context

The first compiler eval ran each case once. Haiku looked better on question recall (0.83 versus 0.67) at a ninth of the cost, and Haiku briefly became the default.

A rerun with three repeats per model (`evals/results/compiler-claude-*-x3-*.json`) showed that the single run had misled:

| Metric, mean (min to max) over 3 runs | Haiku | Sonnet |
| --- | --- | --- |
| Kind accuracy | 0.96 (0.89 to 1.00) | 1.00 (1.00 to 1.00) |
| Question precision | 0.78 (0.67 to 0.83) | 1.00 (1.00 to 1.00) |
| Question recall | 0.78 (0.67 to 0.83) | 0.67 (0.67 to 0.67) |
| Spec tokens | 1004 | 790 |
| Seconds per compile | 11.5 | 7.5 |
| Cost per compile | $0.0015 | $0.013 |

Haiku asks more questions. Against the labels, about a fifth are unneeded, though most of those are on `discount-33`, whose label is debatable. Its decisions also vary between runs. Sonnet gives the same decisions every run, faster, with shorter specs.

## Decision

`backends.DEFAULT_MODELS` sets `sonnet` for the Claude backend. `--model haiku` or `JAMNIK_MODEL=haiku` is the cheap option.

## Consequences

- A compile costs about $0.013 and takes about 7.5 s.
- Sonnet misses the question on `vat` and `password-hash` in every run. Those are the cases to study when tuning `SYSTEM`.
- Single-run evals are not evidence for model choice. `compiler_eval --repeats 3` is the minimum for a decision.
