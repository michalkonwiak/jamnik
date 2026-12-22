# 9. Memory: candidates, an audit log, and staleness by content hash

Status: accepted, 2026-12-21.

## Context

A model compile asks questions when a request is ambiguous in a way that matters. The answers were used once and lost, so the next request about the same rule asked again. Learned facts can also go wrong: a fact can be mistaken, a file it describes can change, and an automatic system that changes what the compiler sees must stay auditable and reversible (product principle: memory with audit and versioning).

## Decision

- An answer becomes a candidate memory, never a fact directly. It reaches compiles after the user confirms it or when the identical answer to the identical question comes back. A rejected memory is not promoted by recurrence.
- Confirmed memories that share a word with the request reach the compiler as facts `M1` to `M5`. They pass through the same grounding as repository facts. A constraint citing one may use only the numbers in its claim.
- Every change is an event with the row before and after it. Any event can be reverted. Nothing is deleted through the CLI.
- A memory may name a source file. Its SHA-256 is stored, and the memory is stale and left out once the file changes, until the user re-pins it.
- Scopes: one repository root, or `user` for personal preferences. A query never reads another repository's scope.
- A claim that looks like a credential is refused.

## Consequences

- The roadmap asked that promotion be gated on the compiler eval. It is not: the eval's fixture cases cannot see a user's memories, so the gate would always pass and prove nothing. The eval gate stays the rule for automatic changes to policy tables or prompts, which JAMNIK does not make.
- Matching is lexical (`repo.query_terms`), so a memory phrased in different words from the request may not be selected. The cap of 5 keeps the cost to the spec small.
- Verified with deterministic tests (`tests/test_memory.py`). No real session has used it yet.

## Amendment (2026-12-22): staleness by reference

Most memories come from answers and name no source file, so the hash rule never made them stale. A memory now also records the references its claim made that the repository had when it was learned (`refs`, from `src/jamnik/refs.py`): paths, commands the repository defines (`make` and `just` targets, package scripts, detected check commands), and identifiers written in backticks that occur in its code. When any of them disappears, the memory is stale, left out of compiles, and `jamnik memory list` and `jamnik doctor` give the reason. Names that did not exist when the memory was learned are not recorded, so a plan ("we will add `refund_order`") never makes a memory stale. `repin` accepts the repository as it is now. Rows stored before this change get their references on first read. A claim with no checkable reference cannot go stale this way; that limit is stated, not solved.
