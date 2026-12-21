# JAMNIK

Engineer the agents. Let the agents engineer.

JAMNIK compiles a short, rough request ("login nie działa jak ktoś wpisze maila z dużymi literami") into a task spec that a coding agent can execute and you can check. It reads your repository first, so the spec names the files to read, the commands that prove the work, and the rules in your `AGENTS.md`. It refuses to invent requirements. Anything it cannot trace to your words or to the repository becomes an assumption you can see, or a question it asks before work starts.

It works with the agents you already use. The model calls go through the `claude` or `codex` CLI you are signed in to, so there are no API keys to configure.

## Install

You need [uv](https://docs.astral.sh/uv/) and at least one of `claude` (Claude Code) or `codex` on your `PATH`.

```sh
git clone https://github.com/michalkonwiak/jamnik && cd jamnik
uv tool install .
```

Then, in the repository you work on, run `jamnik doctor`. It checks git and your git identity, the agent CLIs, the test and lint commands JAMNIK found, the Claude Code hook, and runs left interrupted or unclaimed, and prints the command that fixes each problem. It makes no model calls.

## Use it

Compile a request and print the spec:

```sh
jamnik compile "rabaty się źle liczą przy 33%, popraw"                          # offline, no model call
jamnik compile -b codex -m gpt-6.2-sol "rabaty się źle liczą przy 33%, popraw"  # model compile
```

The default compile is offline: it ranks the files and the doc sections with business rules that match the request, takes process and the Definition of Done from policy tables, and makes no model call. A model compile (`-b claude` or `-b codex`) adds paraphrased requirements, assumptions, and questions, at the cost of one agent-CLI call (about 19k input tokens and 10 to 35 s on Codex). [ADR 0007](docs/adr/0007-token-efficiency-offline-first.md) explains the choice. With a model compile, if the request is ambiguous in a way that matters, JAMNIK asks first and folds your answers into the spec. Add `--json` for the typed spec, `--copy` to put the prompt on the clipboard, or `-t claude` for XML-tagged output.

Compile, review the spec, then start an agent session with it:

```sh
jamnik run --agent codex "dodaj darmową dostawę dla większych zamówień"
```

Compile every prompt you type in Claude Code:

```sh
jamnik install          # this repository
jamnik install --user   # every repository
```

The hook adds an offline spec (no model call) to each prompt. It took 0.1 to 0.2 s on repositories up to 3,300 files, and 0.43 s on a 16,000-file repository once the outline cache was warm (2.4 s on the first run). Start a prompt with `jj ` to get the full model compile instead. Prompts that start with `/`, `!`, or `#`, prompts with fewer than three meaningful words (stopwords and one-letter words do not count), and follow-ups about work in progress ("ok, teraz uruchom testy", "what did you change?", "commit this") pass through untouched. On 40 labeled session prompts the follow-up gate cut the hook's context from 350 to about 220 estimated tokens per prompt without dropping a task (`uv run python -m evals.hook_eval`; the holdout scored 0.8 task recall before one fix, so the final numbers are in-sample).

`jamnik log` lists recent compiles for the current repository.

When the agent says it is done, check its work against the spec:

```sh
jamnik verify           # the latest spec for this repository; --id N for another, --json for the bundle
```

Or let JAMNIK drive the whole loop without a terminal session:

```sh
jamnik run --headless -a codex "rabaty się źle liczą przy 33%, popraw"
jamnik runs              # recent runs and their status
jamnik run --resume 3    # continue run 3 after a crash
```

A headless run creates a git worktree on a branch `jamnik/run-<id>`, runs the agent there, and calls `verify`. Refuted checks go back to the same agent session with only the failing output, up to `--max-rounds` (default 2). High-risk specs get one review from a fresh-context model call. Turns stop at `--max-tokens` or `--max-usd`. The result is committed to the run's branch. If git cannot commit (no identity), the work stays staged in the worktree. `jamnik runs show <id>` prints a run's report again; `jamnik runs take <id>` puts the run's change in your working tree as uncommitted edits and removes the worktree; `jamnik runs drop <id>` discards it. If a run is interrupted (Ctrl-C, a closed terminal, a crash), `jamnik runs` marks it and `jamnik run --resume <id>` continues from its last checkpoint; a run another process is driving is refused. A request that limits the change ("zmień tylko src/x.py", "nie ruszaj testów", "don't touch src/y.py") gets a `Scope` criterion, and `verify` refutes a diff that breaks it. The loop is tested against fake agent CLIs and in one real session per CLI on 2026-12-21 (Codex `gpt-6.2-sol`, Claude Code `sonnet`): both passed the checks and the benchmark's hidden test on the first turn (`evals/results/headless-real-20261221.json`). Fix turns resumed the same session on both CLIs and the review call ran on Codex in a second approved check (`evals/results/headless-real-resume-review-20261221.json`, [ADR 0010](docs/adr/0010-findings-from-real-headless-runs.md)).

`verify` runs only commands the repository defines (the Definition of Done checks and known criterion commands), each once and without a shell. Each check and criterion gets a verdict: `confirmed` or `refuted` from an exit code or from git, or `inconclusive` with the reason, for something to observe or a command the repository does not define. A test to add counts as met when a test file changed and the test command passes. The evidence bundle (commands, exit codes, output tails, HEAD, and a hash of the diff) is stored with the compile. The exit code is 1 when anything is refuted.

### From any MCP client

`jamnik mcp` serves three tools over stdio: `compile` (request, optional `answers`, `backend` defaulting to `offline`), `verify` (the latest or a given compile), and `remember` (an agent suggests a project fact; it stays a candidate until you run `jamnik memory confirm`). The client is already a model, so `compile` makes no model call unless you pass `backend="claude"` or `"codex"`.

```sh
claude mcp add jamnik -- jamnik mcp                                    # Claude Code
```

```toml
# ~/.codex/config.toml
[mcp_servers.jamnik]
command = "jamnik"
args = ["mcp"]
```

```json
// .cursor/mcp.json
{ "mcpServers": { "jamnik": { "command": "jamnik", "args": ["mcp"] } } }
```

The stdio server is tested with the MCP Python SDK client. Registration in each of the three clients is not tested yet.

### Memory

Answers you give to compiler questions are kept as candidate facts. Confirm the ones that are true for the project, and later compiles cite them:

```sh
jamnik memory list                     # candidates and confirmed facts, stale ones flagged
jamnik memory confirm 3                # or: reject 3, forget 3
jamnik memory add "Discounts round half up to whole cents" --source src/shop/cart.py
jamnik memory log                      # every change, with event ids
jamnik memory revert 12                # undo one event
```

A fact with `--source` goes stale when that file changes, and stale facts are left out. `--user` stores a personal preference that applies in every repository.

## What a spec contains

| Section | Source | Checked by |
| --- | --- | --- |
| Requirements | Your words, quoted verbatim, or a repository rule with its fact id | Quote must occur in the request; fact id must exist; numbers must come from you |
| Assumptions | Model inference | Shown to you and the agent as unconfirmed |
| Open questions | Model, only where a wrong guess is costly | Interactive answer loop |
| Context | Files ranked against the request, with symbol outlines | Paths must exist in the repository |
| Workflow, risk, Definition of Done | `policy.py` tables | Deterministic. The model has no say |
| Acceptance criteria | Model | Each must name a command, a test, or an observation |

The compiler reports every claim it drops or demotes as a diagnostic (`J001` to `J008`). See [docs/CONTRACTS.md](docs/CONTRACTS.md).

## Measured so far

On 12 labeled requests (8 Polish, 4 English) against the fixture repository, `uv run python -m evals.compiler_eval`:

| Backend | Kind accuracy | File recall | Question precision | Question recall | Spec tokens | Cost per compile |
| --- | --- | --- | --- | --- | --- | --- |
| offline (default) | 1.00* | 1.00* | n/a | 0.00 | 321 | $0 |
| claude haiku (3 runs) | 0.96 | 1.00 | 0.78 | 0.78 | 1004 | $0.0015 |
| claude sonnet (3 runs, default model compile) | 1.00 | 1.00 | 1.00 | 0.67 | 790 | $0.013 |

\* In-sample: the offline rules (Polish glossary, identifier matching, bugfix patterns) were tuned on these 12 cases on 2026-12-21; before that, offline scored 0.78 and 0.60. On the 25 outcome-benchmark tasks, offline file recall against the reference solutions is 0.88 (`uv run python -m evals.context_eval`), also in-sample. The model rows predate the change. One case moves question recall by 17 points. [docs/TESTING.md](docs/TESTING.md) has the ranges and the commands to repeat the checks. The [outcome benchmark report](docs/OUTCOME-BENCHMARK.md) compares raw prompts, JAMNIK, and pstack on hidden tests and records the partial run.

## Docs

[PRODUCT](docs/PRODUCT.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [RESEARCH](docs/RESEARCH.md) · [CONTRACTS](docs/CONTRACTS.md) · [TESTING](docs/TESTING.md) · [ROADMAP](docs/ROADMAP.md) · [GLOSSARY](docs/GLOSSARY.md) · [SECURITY](SECURITY.md) · [ADRs](docs/adr/)

Author: Michał Konwiak. License: MIT.
