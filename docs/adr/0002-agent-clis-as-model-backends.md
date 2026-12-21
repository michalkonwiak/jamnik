# 2. Use signed-in agent CLIs as model backends

Status: accepted, 2026-12-19

## Context

JAMNIK needs one structured model call per compile. Provider SDKs need API keys, separate billing, and a client per provider. The user already runs `claude` and `codex`, both signed in, and both accept a JSON schema for the final answer (`claude -p --json-schema`, `codex exec --output-schema`).

## Decision

`backends.py` shells out to those CLIs with tools disabled, in an empty temporary directory, with `JAMNIK_INNER=1` set. Neither call loads the user's MCP servers or plugins: `claude` gets `--tools "" --strict-mcp-config`, and `codex` gets `--ignore-user-config --ignore-rules`, so a compile behaves the same on every machine. Sign-in still comes from the user's account. `claude --bare` would skip hooks, but it also drops OAuth sign-in, so the environment variable is the recursion guard instead.

## Consequences

- No keys to manage, and model choice follows the user's subscription.
- Each call carries the CLI's startup cost. In the eval, a call took 8.8 to 17.1 s with Haiku and 6.1 to 9.5 s with Sonnet, with 4 calls running in parallel. How much of that is CLI startup is not measured yet.
- Codex reports no cost in its output, so cost metrics exist only for the Claude backend.
- A direct API backend can be added behind the same `Backend` protocol if latency becomes the bottleneck.
