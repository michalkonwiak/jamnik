# Command line

Everything the desktop app does is also available from the `jamnik` command, which is the Core the app runs. This page is the reference. Install instructions are in the [README](../README.md#install).

## Ask, plan, review, or change

JAMNIK reads from a request what you want back, and does no more than that needs ([ADR 0029](adr/0029-intent-decides-the-workflow.md)):

```sh
jamnik ask "is the discount rounded before or after VAT?"      # one agent turn, the answer on stdout
jamnik ask --mode review "my uncommitted changes"
jamnik runs reply 4 "and for a 33% discount?"                  # goes on in the same session
jamnik run --headless "reject discounts over 100%"             # a change: worktree, checks, verdict
jamnik run --from-run 4                                        # carry out the answer of run 4
jamnik ask --at main "how did this work before?"               # another branch or commit
jamnik run --headless "run the tests"                          # the checks only, no model
```

| Mode | Gives | Starting budget |
| --- | --- | --- |
| `ask` | An answer | 600k tokens |
| `investigate` | How or why, with evidence from the code | 1.5M |
| `plan` | The steps to a change | 1M |
| `review` | An assessment of code or of your current changes | 1.5M |
| `implement` | A change in a worktree, with a verdict | 2M |
| `verify` | The result of the project's checks on your files | No model |
| `autopilot` | As `implement`, with a model review and up to four fix rounds | 4M |

`compile`, `run`, and `ask` print the mode and the reason, and take `--mode` to choose another. The first four read your checkout as it is, uncommitted files included, and change nothing: no worktree, no branch, no checks. A change starts from a copy of your files as they are now, uncommitted ones included, so your checkout stays untouched. With `--at <branch or commit>` a run works on that version instead. JAMNIK prints which code a run works on before it starts, and names the files it leaves out: those that look like secrets, and new files over 5 MB ([ADR 0032](adr/0032-which-code-a-run-works-on.md)).

`jamnik runs reply <id> --mode plan "…"` asks the same session for something else. An answer never turns into a change by itself: `jamnik run --from-run <id>` starts one, in a worktree of its own. With Codex it goes on from the conversation, so the agent does not explore again; `--no-carry`, another agent, or a conversation above about 100k tokens gives it the text of the answer instead ([ADR 0035](adr/0035-one-conversation-from-question-to-change.md)).

### How much JAMNIK does

`jamnik run --as <level>` ([ADR 0037](adr/0037-how-much-jamnik-does-is-the-users-choice.md)):

| Level | The agent gets | Afterwards |
| --- | --- | --- |
| `direct` | Your words | Nothing is checked; the run ends as `changed` |
| `enhance` | Your words, where to look, the project's rules | The checks, no fix round |
| `spec` (default) | The specification | The checks and up to two fix rounds |

The first two run headless and compile offline. `jamnik runs reply <id> "…"` goes on with a change until you take or drop it.

### Limits

A run has up to three limits, all JAMNIK's own. None is a limit of your plan ([ADR 0034](adr/0034-budgets-from-the-task-and-the-record.md)).

| Limit | Option | Claude Code | Codex |
| --- | --- | --- | --- |
| Tokens processed | `--max-tokens` | Stops inside a turn | Stops between turns; one turn can go past it |
| Cost | `--max-usd` | Stops itself, by its own estimate | Reports no cost, so the run does not start |
| Size of the conversation | `--max-context` | Stops inside a turn | Summarizes its conversation and goes on |

Every run has a token limit. JAMNIK proposes it from the mode, the size of the project, the risk, the number of requirements, and the effort, and from the record after five runs of the same kind, and prints the reasons. `jamnik limits --max-tokens 800000` sets your own ceiling for every run (`--project` for this repository only, `--unset` to remove it). `jamnik runs reply <id>` without text lets a stopped run go on; add `--max-tokens` or `--max-context` to allow a different amount.

Tokens processed count every token each model call read or wrote. A call reads the whole conversation again, so the total is many times the size of the conversation. After a run JAMNIK prints the parts, the largest context, and, above 100k tokens, what made it large. [TOKEN-AUDIT.md](TOKEN-AUDIT.md) walks through one real case.

## Compile a request

Compile a request and print the spec:

```sh
jamnik compile "rabaty się źle liczą przy 33%, popraw"                          # offline, no model call
jamnik compile -b codex -m gpt-6.2-sol "rabaty się źle liczą przy 33%, popraw"  # model compile
```

The default compile is offline: it ranks the files and the doc sections with business rules that match the request, takes process and the Definition of Done from policy tables, and makes no model call. A model compile (`-b claude` or `-b codex`) adds paraphrased requirements, assumptions, and questions, at the cost of one agent-CLI call (about 19k input tokens and 10 to 35 s on Codex). [ADR 0007](adr/0007-token-efficiency-offline-first.md) explains the choice. With a model compile, if the request is ambiguous in a way that matters, JAMNIK asks first and folds your answers into the spec. Add `--json` for the typed spec, `--copy` to put the prompt on the clipboard, or `-t claude` for XML-tagged output.

Compile, review the spec, then start an agent session with it:

```sh
jamnik run --agent codex "dodaj darmową dostawę dla większych zamówień"
```

Compile every prompt you type in Claude Code:

```sh
jamnik install          # this repository
jamnik install --user   # every repository
```

The hook adds an offline spec (no model call) to each prompt. It took 0.1 to 0.2 s on repositories up to 3,300 files, and 0.43 s on a 16,000-file repository once the outline cache was warm (2.4 s on the first run). Start a prompt with `jj ` to get the full model compile instead. Prompts that start with `/`, `!`, or `#`, prompts with fewer than three meaningful words (stopwords and one-letter words do not count), follow-ups about work in progress ("ok, teraz uruchom testy", "what did you change?", "commit this"), and questions, reviews, and plans pass through untouched. On 40 labeled session prompts the follow-up gate cut the hook's context from 350 to about 220 estimated tokens per prompt without dropping a task; it is now about 180 on the tune split and 157 on the holdout, where a question and a review labeled as tasks get nothing by design (`uv run python -m evals.hook_eval`; the holdout scored 0.8 task recall before one fix, so the final numbers are in-sample).

`jamnik log` lists recent compiles for the current repository.

When the agent says it is done, check its work against the spec:

```sh
jamnik verify           # the latest spec for this repository; --id N for another, --json for the bundle
jamnik verify --fast    # only the tests that depend on the change; never a full confirmation
```

Or let JAMNIK drive the whole loop without a terminal session:

```sh
jamnik run --headless -a codex "rabaty się źle liczą przy 33%, popraw"
jamnik runs              # recent runs and their status
jamnik runs stats        # what the checks caught, what you kept, what it cost
jamnik run --resume 3    # continue run 3 after a crash
```

A headless run creates a git worktree on a branch `jamnik/run-<id>`, runs the agent there, and calls `verify`. Refuted checks go back to the same agent session with only the failing output, up to `--max-rounds` (default 2). A fix turn that changes nothing, or leaves the same failure with the same output, ends the run there instead of spending another turn. `--level fast|standard|deep` sets how much evidence verification gathers ([ADR 0024](adr/0024-adaptive-verification.md)); by default high-risk specs get `deep`, which adds one review from a fresh-context model call, and the rest `standard`. A check that fails runs once more at the base commit, to tell a failure that was already there from the agent's. Turns stop at `--max-tokens` or `--max-usd`. The result is committed to the run's branch. If git cannot commit (no identity), the work stays staged in the worktree. `jamnik runs show <id>` prints a run's report again; `jamnik runs take <id>` puts the run's change in your working tree as uncommitted edits and removes the worktree; `jamnik runs drop <id>` discards it. `jamnik runs stats` sums up the repository's recent runs from local data: how many times the checks refuted the agent's work (fixed by a later turn, or stopped), how many results you took or dropped, how many verified results you still dropped, and the tokens and time. Open questions in the spec do not stop a headless run: the agent settles each with the reading that changes the least and names its choice in the reply. If a run is interrupted (Ctrl-C, a closed terminal, a crash), `jamnik runs` marks it and `jamnik run --resume <id>` continues from its last checkpoint; a run another process is driving is refused. A request that limits the change ("zmień tylko src/x.py", "nie ruszaj testów", "don't touch src/y.py") gets a `Scope` criterion, and `verify` refutes a diff that breaks it. The loop is tested against fake agent CLIs and in one real session per CLI on 2026-12-21 (Codex `gpt-6.2-sol`, Claude Code `sonnet`): both passed the checks and the benchmark's hidden test on the first turn (`evals/results/headless-real-20261221.json`). Fix turns resumed the same session on both CLIs and the review call ran on Codex in a second approved check (`evals/results/headless-real-resume-review-20261221.json`, [ADR 0010](adr/0010-findings-from-real-headless-runs.md)).

Verification and headless runs execute code from the repository, so they need workspace trust first:

```sh
jamnik trust             # list what the repository can run, then ask
jamnik trust --show      # only list it
jamnik trust --revoke
```

Trust covers the check commands that exist now, the files under `.claude/` and `.codex/`, `.mcp.json`, and `jamnik.toml`. A new check command or a change there asks for trust again. A refused command exits 3 ([SECURITY-MODEL.md](SECURITY-MODEL.md)).

`verify` runs only commands the repository defines (the Definition of Done checks and known criterion commands), each once and without a shell. Each check and criterion gets a verdict: `confirmed` or `refuted` from an exit code or from git, or `inconclusive` with the reason, for something to observe or a command the repository does not define. A test to add counts as met when a test file changed and the test command passes. The evidence bundle (commands, exit codes, output tails, HEAD, and a hash of the diff) is stored with the compile. The exit code is 1 when anything is refuted. The output is the change report ([ADR 0023](adr/0023-change-report.md)): advice (take, read, hold), what changed in behavior by the tests, and each finding with its source, what it rests on, and what to do.

### Models and usage

```sh
jamnik models                                        # installed CLIs, their models and efforts; no model call
jamnik config                                        # what each role uses here, and which scope decided
jamnik config implement codex -m <model> --effort high   # everywhere; add --project for this repository only
jamnik config review unset                           # back to the inherited choice
jamnik usage                                         # the last 30 days in this repository
jamnik usage --all --days 7 --limits --export usage.csv
```

The roles are `compile`, `implement`, and `review`. A flag on a command (`-a`, `-b`, `-m`, `--effort`) wins over the project's choice, which wins over the global one. By default the compile is offline and the review uses the implementing model.

`jamnik usage` counts only calls JAMNIK started, recorded since the ledger exists ([ADR 0025](adr/0025-model-choice-and-call-ledger.md)). It keeps JAMNIK's own calls (compile, review) apart from the agent's turns. Cost is the CLI's estimate at API prices, not a bill; Codex reports none. `--limits` shows the plan windows Codex reports. Claude Code has no command for them; use `/usage` inside it.

### Project rules

`verify` and headless runs enforce rules a repository declares in `jamnik.toml`. Every rule is checked by code, not by a model:

```toml
[rules]
protected = ["db/migrations", "src/billing/*"]   # an agent's change here is refuted
approve = ["infra"]                               # a change here waits for you (inconclusive)
gates = ["test", "lint", "typecheck"]             # roles the repository must define a command for
max_files = 10                                    # refute larger changes
max_lines = 400
tests_intact = true                               # the default

[[rules.boundaries]]
source = "src/shop/domain"
forbid = ["shop.web", "requests", "src/ui"]       # Python modules, JS packages, or paths with "/"
```

A pattern without `*` matches the path and everything below it. A boundary counts only imports the change added. Without the file, `Tests-intact` still applies: removing a test that existed before the change, or adding a skip or xfail marker to one, is refuted unless the request asks for it. A refuted rule goes back to the agent like a failing check; an approval or a missing gate ends the run `inconclusive` without a fix turn. `jamnik doctor` shows the rules in force. The file is covered by workspace trust, and the rules come from your checkout, so an agent cannot change them for its own run.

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

A fact with `--source` goes stale when that file changes. Any fact goes stale when a file, command, or backticked identifier it named no longer exists. Stale facts are left out of compiles, `jamnik memory list` says why, and `jamnik memory repin <id>` accepts the repository as it is now. `--user` stores a personal preference that applies in every repository.

## What a spec contains

| Section | Source | Checked by |
| --- | --- | --- |
| Requirements | Your words, quoted verbatim, or a repository rule with its fact id | Quote must occur in the request; fact id must exist; numbers must come from you |
| Assumptions | Model inference | Shown to you and the agent as unconfirmed |
| Open questions | Model, only where a wrong guess is costly | Interactive answer loop |
| Context | Files ranked against the request, with symbol outlines | Paths must exist in the repository |
| Workflow, risk, Definition of Done | `policy.py` tables | Deterministic. The model has no say |
| Acceptance criteria | Model | Each must name a command, a test, or an observation |

The compiler reports every claim it drops or demotes as a diagnostic (`J001` to `J008`). See [docs/CONTRACTS.md](CONTRACTS.md).

## Measured so far

On 12 labeled requests (8 Polish, 4 English) against the fixture repository, `uv run python -m evals.compiler_eval`:

| Backend | Kind accuracy | File recall | Question precision | Question recall | Spec tokens | Cost per compile |
| --- | --- | --- | --- | --- | --- | --- |
| offline (default) | 1.00* | 1.00* | n/a | 0.00 | 321 | $0 |
| claude haiku (3 runs) | 0.96 | 1.00 | 0.78 | 0.78 | 1004 | $0.0015 |
| claude sonnet (3 runs, default model compile) | 1.00 | 1.00 | 1.00 | 0.67 | 790 | $0.013 |

\* In-sample: the offline rules (Polish glossary, identifier matching, bugfix patterns) were tuned on these 12 cases on 2026-12-21; before that, offline scored 0.78 and 0.60. On the 25 outcome-benchmark tasks, offline file recall against the reference solutions is 0.88 (`uv run python -m evals.context_eval`), also in-sample. The model rows predate the change. One case moves question recall by 17 points. [docs/TESTING.md](TESTING.md) has the ranges and the commands to repeat the checks. The [outcome benchmark report](OUTCOME-BENCHMARK.md) compares raw prompts, JAMNIK, and pstack on hidden tests and records the partial run.
