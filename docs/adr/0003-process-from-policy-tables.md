# 3. Workflow, risk, and Definition of Done come from policy tables

Status: accepted, 2026-12-19

## Context

Skill systems such as pstack let the model pick a playbook by reading descriptions. The same request can get different processes on different runs, and a reviewer cannot tell in advance which process a task will get.

## Decision

`policy.py` holds the process as data: workflow steps per task kind, extra steps per risk level, risk signals, and the Definition of Done built from the repository's own commands. The model may propose the task kind. Everything after that is a table lookup.

## Consequences

- The same kind and risk always produce the same steps. Policy changes are one-line diffs that tests cover.
- The tables are coarse. A task that fits no kind well gets the nearest kind's process. The M1 benchmark will show whether finer kinds are worth it.
