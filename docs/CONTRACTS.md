# Contracts

This page is the reference for the data JAMNIK produces and consumes. The types live in `src/jamnik/ir.py`. `jamnik compile --json` prints a `TaskSpec`.

## TaskSpec invariants

1. `raw` is the request exactly as typed. Renderers print it first.
2. Every `Requirement` has one `origin`:
   - `stated`: `quote` occurs in `raw` as whole words after case, Unicode, and punctuation normalization, and is at least two words long or all of `raw`.
   - `answered`: the user answered a compiler question, and the quote occurs in that answer under the same rule.
   - `repo`: `fact` is the id of a `Fact` in `facts`. Ids `F1`, `F2`, ... are repository facts (commands, agent docs, git). Ids `D1`, `D2`, ... are doc sections such as `docs/domain.md "Shipping"`, with `source` set to `path:line`; `facts` holds only the doc sections a requirement cites.
3. A stated or answered requirement's `text` contains no number absent from the request and the answers. A requirement citing a doc section may use only numbers from that section. Other repository requirements may also use numbers from repository facts and agent docs. Units are ignored (`200ms` is 200), and `1,000` equals `1000`.
4. Every `FileRef.path` exists in the repository.
5. `Criterion.covers` lists only ids of requirements in the same spec.
6. `questions` are blocking. `ready` is true only when `questions` is empty and no diagnostic has severity `error`.
7. `workflow`, `risk`, `risk_reasons`, and `done` come from `policy.py`. Model output never sets them.
8. When no stated or answered requirement survives grounding, the compiler adds `R0` with `text == raw`.
9. `mode` is `ask`, `investigate`, `plan`, `review`, `implement`, `verify`, or `autopilot`, and `mode_reason` says why ([ADR 0029](adr/0029-intent-decides-the-workflow.md)). `intent.route` picks it from the request unless the user chose. A spec stored before modes existed gets its mode from its kind. The first four modes change nothing: their spec has no worktree workflow, and it is always compiled offline.

## Diagnostics

| Code | Severity | Meaning |
| --- | --- | --- |
| J000 | info | Offline compile. No model was used. |
| J001 | warning | A proposed requirement's quote is not in the request. It became an assumption. |
| J002 | warning | A constraint cited a fact id that does not exist. It was dropped. |
| J003 | warning | A proposed file is not in the repository. It was dropped. |
| J004 | info | A command check is not a repository command (optionally with extra arguments), or it chains commands with `&&`, `;`, `|`, or `$(`. |
| J005 | warning | A requirement has no acceptance criterion. |
| J006 | info | The model's task kind differs from the keyword classifier's. |
| J007 | info | No grounded requirement survived. The request itself became `R0`. |
| J008 | warning | A requirement's text added a value the user never gave. It became an assumption. A constraint with an invented value is dropped. |

## Risk signals

`policy.assess_risk` takes the highest level among these signals:

| Signal | Level |
| --- | --- |
| Kind is `migration` | high |
| Request mentions drop, truncate, delete all, or production (also in Polish) | high |
| Request or a context path matches a sensitive area (auth, payments, schema, infra, secrets, CI) | medium |
| More than 5 files in scope | medium |
| A code-changing kind and no test command found | medium |

## Claude Code hook

Input is the `UserPromptSubmit` event JSON on stdin. JAMNIK reads `prompt` and `cwd`.

Output is either nothing (pass through) or:

```json
{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "<rendered spec>"}}
```

The hook passes the prompt through untouched when:

- `JAMNIK_INNER` is set, which means the prompt comes from JAMNIK's own backend call.
- The prompt starts with `/`, `!`, `#`, `<request>`, or `## Request`.
- The request has fewer than 3 terms. A term is a word of two or more letters that is not a stopword, so `add a test` has two.
- Without the `jj ` prefix, `policy.is_followup` says the prompt is a turn about work in progress: an acknowledgement, a session command (commit, push, run the tests), or a question about what was just done ("co zmieniłeś", "what did you change"). A prompt that names a file or an identifier that exists in the repository is never a follow-up.

- Without the `jj ` prefix, the request asks for an answer, a review, or a plan. The agent has the question already.

The hook exits 0 on every error.

## Verification

`jamnik verify` produces a `verify.Bundle`: `compile_id`, `at`, `head`, `diff_sha256`, `changed_files`, `checks`, `criteria`, `runs`, and `behavior`. Each `Finding` has `id`, `statement`, `verdict`, `reason`, `command`, `basis` (`executed`, `static`, `observation`, `model`), `decision` (an inconclusive finding that waits for the person), `limits`, and `action`. Each run is an `Evidence` with `command`, `exit_code`, `seconds`, `tail` (secret values masked), `timed_out`, `sandbox` (`macos-seatbelt` or `none`), and `selected` (the test files of a narrowed run, empty for a full run).

When the last full run of the test command took 30 s or more, `verify` first runs the test files that depend on the change ([ADR 0018](adr/0018-test-selection.md)). If they fail, `DoD-test` is `refuted` and the reason says the full suite was not run. If they pass, the full suite runs and decides. A run records the git tree it verified (`verified_tree`) and does not commit or `take` a different one.

Check commands run confined where the OS allows it ([ADR 0017](adr/0017-check-sandbox.md)). `JAMNIK_CHECK_SANDBOX` is `auto` (default: macOS Seatbelt when available, otherwise unconfined), `require` (a check that cannot be confined does not start; its verdict is `inconclusive`), or `off`. Inside the sandbox, package managers run offline (`UV_OFFLINE=1`, `npm_config_offline=true`, `PIP_NO_INDEX=1`, `YARN_ENABLE_OFFLINE_MODE=1`, `CARGO_NET_OFFLINE=true`, `GOPROXY=off`) and `TMPDIR` points to a directory removed after the check. A confined check that fails with a denial in its output (`sandbox.BLOCKED`: DNS failure, `Operation not permitted`, a package manager held offline) is `inconclusive`, not `refuted`.

1. Only commands the repository defines run: the commands for the `test`, `lint`, `typecheck`, and `check` roles, and criterion commands that pass `compiler.is_known_command` against the current scan. Each runs once, without a shell, with a per-command timeout (600 s by default).
2. A `Finding` is `confirmed` on exit 0, `refuted` on any other exit code, and `inconclusive` on a timeout or a command that cannot start.
3. A test to add (`AddTest`) is `refuted` when no test file (`repo.is_test`) changed, `confirmed` when one changed and the repository's test command passes, `refuted` when that command fails, and `inconclusive` when the repository has no test command. Whether the new test checks the right thing is not judged.
4. A stated scope (`StayIn`, criterion id `Scope`) comes from `policy.scope`. "zmień tylko src/x.py" or "only touch src/x.py" sets `allowed`; "nie ruszaj src/y.py" or "don't touch src/y.py" sets `forbidden`; "nie ruszaj testów" or "don't touch the tests" sets `keep_tests`. Only paths that exist inside the repository count. It is `refuted` when a changed file is outside `allowed`, under `forbidden`, or, with `keep_tests`, a test file that existed at HEAD (adding a new test is allowed); otherwise `confirmed`. Read-only tasks get no scope.
5. A criterion with an unknown command or an observation is `inconclusive`, with the reason. Agent claims never produce a verdict.
6. Project rules (`rules.py`, [ADR 0021](adr/0021-engineering-layer.md)) add checks for every kind that changes files. They are read from `jamnik.toml` in the origin repository (`trust.origin`), never from the run's worktree. `Tests-intact` is on without the file. When a test file that existed at HEAD lost a test function, gained skip or xfail markers, or had a test function's code edited, and the suite passed, `verify` runs the HEAD version of that file against the changed code (the trusted test command narrowed to a twin file `<name>__jamnik_before`, removed afterwards). If it passes, the change hid nothing and there is no finding. If it fails, a removed or disabled test makes `Tests-intact` `refuted`, and an edited one makes `Tests-edited` `inconclusive`. When the old file cannot run alone (the test command takes no files) or the suite already failed, a removed or disabled test refutes by name. None of this applies when the request asks to remove or skip tests. `Rules-protected` (a changed file matches `protected`), `Rules-boundary` (a file under a boundary's `source` gained an import that matches `forbid`; imports present at HEAD do not count) and `Rules-size` (over `max_files` or `max_lines`) are `refuted`. `Rules-approve` (a changed file matches `approve`), `Tests-edited`, `Rules-gates` (a role in `gates` has no command) and `Rules` (the file cannot be read) are `inconclusive`: they wait for a person and cost no fix turn. No model takes part in any of them.
7. For read-only kinds (`investigate`, `review`), the one check is that `git status` shows no change.
8. `diff_sha256` hashes `git diff HEAD` plus untracked files. Secret-looking untracked files contribute their path only.
9. Exit codes: 0 when nothing is refuted, 1 when anything is refuted, 2 when the repository has no compiled spec, 3 when workspace trust refuses (see below).
10. `behavior` (ADR 0023) is `null` for read-only kinds, when the suite failed, and when neither code nor an existing test changed. `added` lists the change's test functions (parameters dropped) that fail on HEAD, run in a temporary git worktree under JAMNIK's store with the changed files under test directories and the changed test files copied in, the trusted test command narrowed to the changed test modules, confined like any check, the worktree removed afterwards; `added_files` the change's test files that do not load there. `changed` and `removed` list old tests (from the `Tests-intact` runs) that fail on the changed code, split by whether the change kept a test of that name. `untested` lists changed source files no test module imports or names. `added` is `null` when not determined, and `notes` says why (no test changed, the runner cannot run single files or its output is not read, the run did not finish or named no failing test) or that the output was cut short. It never changes a verdict or the exit code.
11. `jamnik verify` and the headless run report print the change report (`report.build`): advice (`hold` when a check confirmed a problem, `read` when anything else needs the person, `take` only when every item is confirmed, and `read` when nothing was checked), the behavior delta, then items ordered `problem`, `decide`, `risk`, `unverified`, `confirmed`, each with its source, reason, and action. A model finding is always `risk`. `Behavior-untested` is `risk`; `Behavior-added` is `unverified` when added behavior was not determined.
12. `verify` takes a level (ADR 0024). At `fast`, the test role runs the test files that depend on the change when `selection` bounds them; when they pass, `DoD-test` is confirmed with that scope in its statement and a `Level-fast` finding is `inconclusive`, so nothing at `fast` reports the full suite as confirmed; when they fail, `DoD-test` is `refuted`. The change's tests are not run on HEAD at `fast` (`behavior.added` is null). The report carries `level` and `not_run` (checks left out by the level or the user).

## Headless runs

A run's `mode` decides what applies. Points 1 to 7 describe `implement` and `autopilot`. For the others:

- **`ask`, `investigate`, `plan`, `review`** work in the checkout itself, with no worktree, branch, commit, or check (`branch` is empty). The agent may read and not edit. The reply is the result: status `answered`, whole up to 60,000 characters, and in `exchanges` with its question. A run without a reply is `failed`. When a file changed while the agent worked, `note` names it, because JAMNIK cannot tell whose edit it was. `take` and `drop` are refused.
- **`verify`** runs the project's checks once on the checkout as it is, with no agent, no behavior delta, and no model.
- **`jamnik runs reply <id> "…"`** (`runs.reply`) sends a further message to the session of a finished run. Without text it has the agent fix what the checks refuted, or lets a run that a limit stopped go on, with the same budget again or the one given. `mode` may be another read-only mode for that reply; `implement` and `autopilot` are refused, because a change is always a run of its own. On a change that nobody took or dropped, the turn runs in the same worktree. When it changes no file, the verdict before it stands and `stood` is true; otherwise `verify` runs again, except at `direct`. A run stopped by the size of its conversation needs a larger limit to go on.

`help` (ADR 0037) sets how much JAMNIK adds to a run. `spec` is what this section describes. `enhance` gives the agent the request, the starting points, and the project's rules (`policy.CONTRACT[implement]`) instead of a specification; the spec need not be `ready`, there are no fix rounds and no review. `direct` gives it the request alone and ends as `changed` without checks. Both compile offline. `files` lists what the run changed so far.

Every run records its `tree` (ADR 0032): `kind` (`live`, `snapshot`, `commit`), `commit`, the `ref` asked for, `changed` (uncommitted files in it), and `left_out`. A follow-up in the checkout records it again. A read-only run with a `ref` works in a detached worktree, which `drop` removes.

`jamnik run --headless` produces a `loop.RunState`, stored in the `runs` table after every phase. A run starts at `execute`. When `verify` refutes a Definition of Done check that has a command, the command runs once at the run's base commit in a temporary worktree; if it fails there too, its id goes to `preexisting`, and every id checked goes to `baselined` (ADR 0024). `Limits.level` (`fast`, `standard`, `deep`, or null) sets the verification level; null means `deep` for `risk: high` and `standard` otherwise.

1. The run works in a git worktree under `$JAMNIK_HOME/worktrees` on a new branch `jamnik/run-<id>`. It starts from a commit JAMNIK makes on that branch from `HEAD` and your uncommitted files, or from the commit given with `--at`. Files with secret-looking names and new files over 5 MB are left out and listed in `tree.left_out`. Your working tree is never modified. The agent runs without your MCP servers and Codex config (Claude: `--strict-mcp-config --disable-slash-commands`, which also leaves out your skills; Codex: `--ignore-user-config`, with which it still finds your skills); the project's own agent docs still load. `--user-tools` turns this off for the run, and resuming keeps the choice.
2. The agent gets the spec with the unattended workflow (`policy.workflow(..., unattended=True)`): a high-risk task puts its plan and rollback path in the report instead of stopping for approval, and does not ask for its own review. The agent's last reply is kept in `message`, separate from JAMNIK's `note`. Open questions become assumptions the agent settles with the reading that changes the least and names in its final message, because nobody can answer during the run (ADR 0020).
3. Verdicts come from `verify` only. The agent's report never sets a status. A check that is refuted runs once at the run's base. When it fails there too, it is listed in `preexisting`, marked in the fix prompt as failing before the change, and shown in the report. For a `bugfix` it still costs fix turns, because the task may be about it. For any other kind, when every refuted check was already failing before the run, no fix turn is spent: the run finishes `inconclusive` with a note naming those checks.
4. A refuted check costs at most `--max-rounds` (default 2) fix turns, which resume the same agent session. A fix turn that changed no file, or that left the same checks refuted with the same output (timings, hex addresses, and temporary paths ignored), ends the run `refuted` with a note that another turn is unlikely to help. A turn that would start past `--max-tokens` or `--max-usd` does not start; the run ends `over_budget`. A Claude Code turn also stops at the first tool result past the budget; Codex reports tokens only when a turn ends. `stopped_by` says which limit it was: `tokens`, `usd`, or `context`. The token limit is `budget.propose`'s figure unless the user chose one, and `limits.basis` holds its reasons. A cost limit with Codex is refused before the run exists. These are JAMNIK's own limits, not limits of any plan ([ADR 0034](adr/0034-budgets-from-the-task-and-the-record.md)).
5. A review runs once, only at the `deep` level with a non-empty diff and passing checks, and only when `--review` is on (the default). It is a tool-free structured call to the same CLI and model as the agent, with a fresh context. It reads the spec, the full text of the doc sections the spec cites (from the origin repository, never the worktree), and the diff. Its findings are shown to the user as possible problems the checks did not confirm, and they appear in the change report as `risk` items with basis `model`. They cost no fix turn and do not change the status (ADR 0022).
6. The finish phase commits the changed files to the run's branch, leaving out secret-looking paths and dependency or build directories (`repo.SECRET`, `repo.SKIP_DIRS`). If git cannot commit, for example because no git identity is configured, the files stay staged in the worktree, the run's note gives git's reason, and the status still follows the verdicts. JAMNIK never sets an author for you.
7. Final status: `verified` when nothing was refuted, every repository check (`DoD-*`) was confirmed, and something was confirmed; a repository check that could not decide (timeout, sandbox denial) makes the run `inconclusive` with the reason in `note`; `refuted` at the round cap; `inconclusive` when no check could decide; `no_change` when the agent changed no file, in which case no check runs and the worktree and branch are removed; `changed` when the agent changed files and nothing checked them (`direct`); `over_budget`; or `failed` when the agent CLI failed.
8. Exit codes: 0 for `verified`, `answered`, and `changed`, 1 for any other final status, 2 when the run cannot start or the id is unknown, 3 when workspace trust refuses.
9. `jamnik run --resume <id>` continues from the last checkpoint. An agent turn that was cut off goes on in its session once the CLI has named one; any other phase that was cut off runs again. A taken or dropped run cannot be resumed (exit 2). One process drives a run at a time: driving, taking, or dropping holds `$JAMNIK_HOME/locks/run-<id>.pid`, and a run held by a live process exits 2 ("in progress"). A lock left by a dead process is taken over. `jamnik runs` lists a `running` run with no live holder as interrupted, with the resume command. Ctrl-C keeps the last checkpoint and exits 130.
10. `jamnik runs take <id>` applies a finished run's change (base to worktree, committed or staged) to your working tree as uncommitted edits, then removes the run's worktree and branch. If any hunk does not apply, nothing changes and the run stays (exit 1). Taking a run twice exits 2.
11. `jamnik runs drop <id>` removes the run's worktree and branch and leaves your tree alone. Dropping twice changes nothing.
12. `jamnik run --from-run <id>` (`basis_run`) builds on the last answer of that run (ADR 0035). `basis.session` is set when the agent goes on from that conversation; null means it got the answer's text. `basis.changed` names files that differ from what the answer was about, and the prompt names them too. The answered run does not change.
13. `jamnik runs show <id>` prints the run's last report (verdicts, the agent's reply, JAMNIK's note, changed files, the trace path) and changes nothing.

## Workspace trust

`src/jamnik/trust.py`, [ADR 0015](adr/0015-workspace-trust.md), [SECURITY-MODEL.md](SECURITY-MODEL.md).

1. A trust record belongs to an origin repository: a run's worktree maps to the main checkout through `git rev-parse --git-common-dir`. It stores the check commands found when trust was granted and a SHA-256 over every file under `.claude/` and `.codex/` and over `.mcp.json` and `jamnik.toml` (links by target path, never followed).
2. Level `trusted` when the record exists, no check command was added, and the hash matches; `changed` when either differs; `untrusted` with no record.
3. `trust.require(path, command)` raises `Untrusted` (message starting `workspace trust:`) unless the origin is `trusted`, the worktree's own agent configuration hashes the same as the trusted one, and `command`, when given, is a trusted check command.
4. Called by `verify.run_command`, every agent turn (`agents._call`, which returns exit 126 without starting the CLI), `loop.start`, the CLI `verify`, `run --headless`, and `run --resume` (exit 3), and the Core `runs.start` and `runs.resume` (`-32001`). A run refused mid-way ends `failed` with failure kind `untrusted`.
5. `jamnik trust` shows the surfaces and asks (default no); `--yes` grants, `--show` only shows, `--revoke` removes the record. Granting is refused for a repository owned by another user.

## Memory

1. Rows belong to one scope: a repository root, or `user`. Every query reads its own repository's scope and `user`, never another repository's.
2. An answer to a compiler question (CLI or MCP `answers`) becomes a `candidate`, and so does a claim sent through the MCP `remember` tool. A candidate reaches compiles only after `jamnik memory confirm` or when the identical answer to the identical question is proposed again. A `rejected` memory is not promoted by recurrence.
3. Compiles get at most 5 confirmed memories that share a word with the request, as facts `M1` to `M5`, with the memory's file or `memory #<id> (<origin>)` as source. A constraint citing an `M` fact may use only numbers from that fact's claim (J008 otherwise).
4. A memory with a `source` file stores the file's SHA-256. When the file's content no longer matches, the memory is stale and is left out until `jamnik memory repin`. A memory also stores `refs`, the paths, commands, and backticked identifiers its claim named that existed when it was learned; when one no longer exists, the memory is stale for the same treatment (ADR 0009, amendment). `jamnik doctor` reports stale memories and agent docs (`AGENTS.md`, `CLAUDE.md`, ...) that name files or commands the repository no longer has. A named path still exists when it matches a file or directory from the root or from any directory below it (`ir.py`, `src-tauri/tauri.conf.json`). A named command is gone only when it certainly fails: a make or just target no Makefile or justfile defines, `npm/pnpm/yarn run <script>` with no package defining the script, or `npm <word>` that is neither a script nor an npm command. pnpm and yarn shorthand (`pnpm vitest`) is never reported, because it may run a dependency's binary. A symlinked agent doc is reported once.
5. Every change writes an event with the row before and after it. `jamnik memory revert <event>` restores the row before; reverting a creation forgets the memory.
6. A claim that looks like a credential (provider key prefixes, or 32 or more unbroken token characters) is refused.

## MCP tools

`jamnik mcp` serves over stdio.

- `compile(request, repo=".", backend="offline", model=None, answers=None, target="markdown")` returns `compile_id`, `ready`, `questions`, `prompt` (rendered for `target`), and `spec` (the `TaskSpec` as JSON). Every call is recorded like `jamnik compile`.
- `verify(repo=".", compile_id=None, timeout=600)` returns the `verify.Bundle` fields plus `refuted`, and stores the bundle. With no compile for the repository it fails with an error.
- `remember(claim, repo=".", source=None)` stores the claim as a candidate memory and returns `id`, `status`, and `confirm_with` (the CLI command that confirms it). A refused claim returns `error` instead. Nothing an agent sends this way reaches a compile until the user confirms it.

## Core protocol

`jamnik serve` speaks JSON-RPC 2.0 over stdio, one JSON object per line ([ADR 0011](adr/0011-desktop-shell-over-a-local-core-protocol.md)). It opens no network port.

1. `initialize` returns `protocol` (now `2.2`), `core_version`, and the method names. A client refuses a major version it does not know. Adding a method or an optional parameter is a minor version; removing or changing one is a major version.
2. Methods and their parameter and result types are `runtime.METHODS`. `jamnik serve --schema` prints them as JSON Schema; `jamnik serve --typescript` prints `desktop/src/core/protocol.ts`, and `tests/test_runtime.py` fails when that file is stale.
3. Errors: `-32700` not JSON, `-32600` not a request, `-32601` unknown method, `-32602` invalid parameters, `-32001` Core refused (the message says why), `-32603` an internal error. An internal error never stops the server.
4. `runs.start` creates the run, starts `jamnik run --resume <id>` in its own process group, and returns `run_id` at once. A run outlives the server.
5. While a run is watched, every change of phase, status, tokens, or closed state sends a `run.event` notification with the run. `interrupted` is true when the run is `running` but no live process drives it.
6. `runs.cancel` sends SIGINT to the run's process group; the run keeps its last checkpoint and can be resumed. `runs.resume` starts a new child for an interrupted run only; a live, finished, or closed run is refused.
7. A run whose agent call failed carries `failure`: `limit`, `auth`, `missing`, `timeout`, `untrusted`, `unsupported` (the CLI rejected an option JAMNIK passes), or `other`, with advice (`src/jamnik/failures.py`). The markers are matched in the CLI's error text; an unrecognized error is `other` and the note keeps the original text. A missing agent CLI fails the run instead of crashing its process.
8. `runs.start` and `runs.resume` are refused while another run started by the same Core process is still working: one agent run at a time ([PROVIDER-COMPLIANCE](PROVIDER-COMPLIANCE.md), P-07).
9. `runs.diff` returns the run's change against its base without touching the index, so it is safe during a run. It includes new files and leaves out secret-looking files and dependency or build directories, as staging does. Runs carry `intent` from their spec.
10. `trust.show`, `trust.grant`, and `trust.revoke` take `repo` and return a `Trust` (level, surfaces, changes, owned). `Project.trust` carries the level. `runs.start` and `runs.resume` are refused until the repository is trusted.
11. `providers.list` returns each provider's installation, sign-in state, models, and efforts, read from its CLI. `usage.limits` returns the plan windows the provider reported, or `reason` when there are none. Both can take a second, so they and `doctor` answer from a worker thread; replies can arrive out of request order.
12. `settings.get` returns the choices at each scope and, per role, the choice that applies with its `scope`. `settings.set` replaces one scope's choices. A null `backend` in `compile`, or a null `agent` in `runs.start`, means the settings decide ([ADR 0025](adr/0025-model-choice-and-call-ledger.md)).
13. A run's `model` and `effort` are what JAMNIK asked for; `models` is what the CLI reported, empty when it reported nothing. The same holds for `model` and `reported` of a call in `usage.calls`.
14. `usage.report` aggregates the recorded calls. Every count was reported by a CLI; null means no CLI reported it. `cost_usd` is the CLI's estimate at API prices. `cost_per_taken` is null unless every call in the period has a cost. `previous` is null unless recording covered the whole earlier period, and `periods` never start before recording did.
15. `usage.insights` returns observations over the same record, each with the runs it rests on ([ADR 0036](adr/0036-usage-says-what-stands-out.md)). `estimate` marks a figure worked out from sizes. `itemised` counts the runs whose record lists what the agent did.
16. `usage.export` writes the filtered calls as CSV or JSON to the path the user picked.
17. A type that differs between a request and a response (a default that is always present in a response) appears in the TypeScript as `<Type>` and `<Type>Input`.
18. `git.*` methods work on the user's checkout ([ADR 0026](adr/0026-git-in-the-users-checkout.md)). Those that change it return the new `GitStatus`. `git.commit` takes `GitStatus.staged`, `git.stage_hunks` takes `FileDiff.digest`, and `git.push` takes `GitStatus.push` and `head`; Core refuses (`-32001`) when they no longer match. Paths must be in the current status; they are never read as patterns. `git.pull` only fast-forwards, and no method forces a push. `git.discard` keeps what it takes away, `GitStatus.discarded` lists it, and `git.put_back` restores it. A refusal changes nothing, except that a failed `git.pull` may have fetched.
19. `pulls.*` methods work on the pull requests of the remote's forge ([ADR 0027](adr/0027-pull-requests-through-a-forge.md)). `pulls.state` says whether they can work, with `reason` and `fix` when not. Only `pulls.create` and `pulls.comment` publish, with exactly the text they were given. `readiness` lists what GitHub reports; `evidence` is what JAMNIK verified on this machine, null when no taken run matches the branch, and `exact` only when the verified tree equals the branch's tree. `pulls.review` makes one model call and is refused while another review runs.
20. `runs.open` lists the runs in every listed project that nobody took or dropped, and starts their events. `runs.search` searches a project's whole history, or every listed project when `repo` is null; every word must match. Both return a `RunBrief`, without evidence. `runs.list` holds the latest 50.
21. `route` says which mode a request would get and why, without compiling it. `tree.preview` says which code a run would work on, and `budget.propose` what it may spend, why, and what the agent CLI can hold to (`holds`). Neither starts anything. 2.0 removed `budgets` from `initialize` and `uncommitted` from `compile`, which these two replace.
22. A run's `spend` splits its tokens into `fresh_input`, `cached_input`, and `output`, which add up to `processed`. `reasoning` is part of the output. `peak_context` is the largest input of one model call, and `requests` counts the calls; both are null when the CLI does not report calls one by one. `budget` and `budget_spent` are JAMNIK's own. `causes` names the largest steps. While a turn runs, `live` holds what it has used and done so far. `actions` lists what the agent did: a command or a file, the size of what came back, and whether it failed.
23. `editor.list` returns the editors found on this computer. `editor.open` opens a file inside the repository, or inside a run's copy of it, and refuses a path that leads outside. A run's `named` are the files its answers name that exist, and `since` is when the work under way began.
24. `runs.check` runs the repository's checks on a finished change, without a model. `attachments.add` keeps a picture (PNG, JPEG, GIF, WebP, up to 10 MB) and returns the id that `images` of `runs.start` and `runs.reply` takes; Core refuses images for an agent whose `sees_images` is false.
25. `files.search` completes a path from the files JAMNIK's scan lists, so no secret-looking name is offered. `skills.list` and `extensions.list` return what the agent CLIs find by themselves. Of an MCP server they return the name and whether it is on, never its settings.
26. `memory.list` gives each fact `stale`: why Core stopped using it, or null. `memory.repin` says a stale fact still holds. `memory.revert` undoes one event of `memory.events`.

## Model output

The model fills `compiler.Draft` through a strict JSON schema from `compiler.draft_schema()`. Every object lists all properties as required and sets `additionalProperties: false`, which both the Claude and Codex CLIs accept.

A draft constraint can cite a bare fact id such as `F5` or include its exact source as `F5 (AGENTS.md)`. Grounding stores the canonical id and rejects a reference whose source does not match.
