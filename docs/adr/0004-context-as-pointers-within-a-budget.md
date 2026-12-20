# 4. Context is ranked pointers and outlines within a token budget

Status: accepted, 2026-12-19

## Context

Long inputs degrade model accuracy, and relevant material in the middle of a prompt is used least (see docs/RESEARCH.md). The executing agent can read files itself.

## Decision

The rendered spec lists paths, outlines, and source pointers for cited doc sections. The compiler sees selected doc excerpts and retains the cited excerpts in the structured `TaskSpec`. The renderer orders sections as request, requirements, context, workflow, criteria, then Definition of Done. It trims outlines and then files towards the target budget (3,000 estimated tokens, or 1,200 in the hook). It preserves the request and requirements even if they exceed that budget.

## Consequences

- Specs stay short. Measured means were 274 to 1,009 estimated tokens in the compiler eval.
- The agent spends a tool call per file it reads. That is cheaper than carrying unread files in every turn.
