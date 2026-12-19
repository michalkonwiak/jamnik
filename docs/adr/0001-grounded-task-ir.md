# 1. A typed task IR where every requirement has an origin

Status: accepted, 2026-12-19

## Context

Prompt rewriters return better-sounding prose. Nothing stops them from adding a business rule the user never stated, such as a free-shipping threshold or a password policy. The agent then implements the invention as if the user asked for it. Prose cannot be checked for that. A structure can.

## Decision

The compiler's output is `TaskSpec` (`ir.py`). A `Requirement` must carry an `Origin`: `Stated` with a verbatim quote, `Answered` with the user's answer, or `FromRepo` with a fact id. There is no inferred origin. Inferences are `Assumption` objects, which renderers label as unconfirmed. `compiler.ground` checks quotes, fact ids, file paths, and numbers in requirement text, and records every change as a diagnostic.

## Consequences

- An invented requirement cannot reach the agent labeled as a requirement. It can still appear as an assumption, which the user sees.
- Quote matching is lexical after normalization. A model that paraphrases instead of quoting loses the requirement to the assumptions list. That is the safe direction to fail.
- The IR is independent of the model and of the target agent. A new backend or target touches one module.
