# Security model

This document describes the security boundaries JAMNIK enforces in code, the risks it analysed, and the risks that remain. The short form for users is in [SECURITY.md](../SECURITY.md). The decision record is [ADR 0015](adr/0015-workspace-trust.md).

Status: describes the code on `main` as of 2026-12-21. Each boundary names the test that checks it. Statements about provider CLIs cite their documentation, checked on 2026-12-21 (the `developers.openai.com/codex` pages now redirect to `learn.chatgpt.com`); they can change with a CLI release. Checked locally against Codex CLI 0.177.4.

## Assets and attackers

Assets:

- the user's machine and account, which run every command JAMNIK starts;
- provider credentials (API keys, CLI sign-ins);
- secrets in the repository and in the environment;
- the user's working tree, which changes only when the user takes a run.

Attackers considered:

1. **A hostile repository.** The user clones a repository and opens it in JAMNIK. Its build files, agent configuration, and documents are written by someone else.
2. **A manipulated agent.** Text in the repository (prompt injection) or a model error makes the agent write files that the next step will execute.
3. **A changed repository.** A repository the user trusted gains a new check command or new agent configuration, for example after `git pull`.

Out of scope: an attacker who already runs code as the user, a compromised provider CLI, and a compromised model provider.

## Operations and what they execute

| Operation | Runs repository code | Needs trust |
| --- | --- | --- |
| Scan, search, compile (offline or with a model) | No. The compile call has no tools and runs in an empty directory. | No |
| `jamnik doctor`, `jamnik trust --show`, `trust.show` | No | No |
| `jamnik verify`, MCP `verify` | Yes: the repository's check commands | Yes |
| Headless run (`jamnik run --headless`, `runs.start`), resume | Yes: agent sessions, then the check commands | Yes |
| Read-only run (`jamnik ask`, modes ask, investigate, plan, review), follow-up (`runs.reply`) | An agent session in the checkout that may read and not edit. No check commands by JAMNIK | Yes |
| Interactive `jamnik run` | The agent CLI opens in your terminal and applies its own trust prompt | No (the CLI decides) |
| Stage, commit, switch, pull (`git.*`) | Only the repository's commit hooks, and only when the user leaves them on. They run with the user's permissions, outside the check sandbox. Clean and smudge filters from the user's git configuration run as in any git command. | For hooks |
| `git.push` | The pre-push hook, on the same terms. Publishes the confirmed commit to the confirmed branch. | For the hook |
| Read pull requests (`pulls.state`, `list`, `show`, `diff`), open one in the browser | No. Runs the user's `gh`, which contacts the remote's host. JAMNIK never reads its token. | No |
| `pulls.create`, `pulls.comment` | No. Publishes exactly the text the user confirmed, through `gh`. | No |
| `pulls.review` | No. One model call without tools, on the description and the diff without secret-looking files. | No |
| Model list and plan limits (`providers.list`, `usage.limits`) | No. Runs the user's agent CLIs (`--help`, sign-in status, and two read-only `codex app-server` methods) outside the repository. | No |
| `jamnik runs take` | No. Applies a diff with git hooks and filters off. | No |

## Workspace trust

JAMNIK keeps a trust record per repository (the origin repository of a worktree). The record holds:

- the check commands found when the user trusted the repository;
- a SHA-256 hash over every file under `.claude/` and `.codex/`, and over `.mcp.json` and `jamnik.toml` (`trust.AGENT_CONFIG`). `jamnik.toml` holds the project rules that `verify` enforces on an agent's change; it is hashed so that neither a pulled change nor an agent in its worktree can loosen them without the user trusting the repository again. `verify` reads the rules from the origin repository, never from the worktree. The high-risk review reads the business rules it quotes from the origin repository too, so an agent cannot rewrite the docs its change is judged against.

A narrowed test run (test selection, and the old-tests check of `Tests-intact`) passes test files to the trusted test command. Each must be a relative path inside the repository, without `..`, that names an existing test module the full command would collect. The old-tests check writes the HEAD version of a test file as a twin next to it and removes it after the run: HEAD is code the user trusted, not the agent's. Symbolic links count by their target path and are never followed. Whole directories count, so a file type a CLI adds in a later release is covered without a JAMNIK change.

`trust.require` runs before each operation in the table that needs trust. It refuses with a message that starts `workspace trust:` when:

1. the repository has no trust record;
2. a check command was added, or an agent configuration file changed, since trust was granted (level `changed`);
3. the command to run is not one of the trusted check commands;
4. the agent configuration in a run's worktree differs from the trusted configuration of its origin repository.

Rules 3 and 4 hold even inside a run. The agent edits files in its worktree; if it adds a `check:` target or plants a hook, JAMNIK refuses to run it and fails the run with the `untrusted` failure kind.

Where it is enforced:

| Call site | Behaviour on refusal |
| --- | --- |
| `verify.run_command` | Raises before any process starts |
| `agents._call` (every agent turn) | Returns exit 126 with the message; the agent CLI never starts |
| `loop.start`, `loop._step` | Refuses to start; a running run ends `failed` with the message |
| Core `runs.start`, `runs.resume` | JSON-RPC error `-32001` (refused) |
| CLI `verify`, `run --headless`, `run --resume` | Exit code 3 |

Granting trust:

- `jamnik trust` lists what the repository can run, grouped into what a JAMNIK run executes or loads and what is present but not loaded, then asks. The default answer is no. `--yes` skips the prompt.
- The desktop app shows the same list in the inspector and in a failed run, with a Trust button.
- Trust is refused for a repository owned by another user.
- `jamnik trust --revoke` and the desktop app's Revoke button remove the record.

The choice of provider, model, and effort is stored in JAMNIK's own database, never read from the repository, so a cloned repository cannot decide what the user's account pays for ([ADR 0025](adr/0025-model-choice-and-call-ledger.md)). A model or effort name cannot start with a dash, so it cannot become a CLI option (`tests/test_models.py`).

Tests: `tests/test_trust.py`. Mutation checks on 2026-12-21, each run against the test file: removing the check in `verify.run_command` failed 3 tests; removing the worktree configuration check failed 1; removing the git hardening failed 1; removing the argument check failed 9; hashing only top-level files instead of whole directories failed 6; allowing other `--dangerously-*` flags failed 1.

## Risk analysis

### Hooks

Claude Code runs the hooks in a project's `.claude/settings.json` during `claude -p`, "even in a folder you've never trusted", unless `--bare` is passed ([Run Claude Code programmatically](https://code.claude.com/docs/en/headless)). `--bare` also turns off subscription sign-in, so JAMNIK does not pass it (ADR 0012).

Controls:

- Hooks are agent configuration, so they are covered by the trust hash. A hook added after trust makes the repository `changed`.
- An agent cannot add a hook for its next turn: rule 4 compares the worktree's configuration with the trusted one before every agent turn.
- Claude Code gets `--disallowedTools` rules that deny edits to the agent configuration files, `.claude/**`, `.codex/**`, and `.git/**` (`agents.PROTECTED_EDITS`). Rule 4 is the backstop if a tool writes there anyway.
- Git hooks never run from JAMNIK's own git calls: every call passes `-c core.hooksPath=/dev/null` (`repo.GIT`). The exception is a commit or push the user makes in the app with hooks on: `vcs._allow_hooks` requires trust and refuses while the hooks directory in the work tree has uncommitted changes (`tests/test_vcs.py`). `tests/test_trust.py` first proves the planted `post-checkout` hook fires under plain git, then that JAMNIK's calls do not fire it.

Codex also has hooks: `.codex/hooks.json` and `[hooks]` tables in `.codex/config.toml`. Codex loads project-level hooks only for projects it trusts, and it asks the user to review each non-managed hook by its hash before it runs ([Codex hooks](https://developers.openai.com/codex/hooks)). JAMNIK never passes `--trust`, and `providers.check_argv` refuses every flag that starts with `--dangerously`, including `--dangerously-bypass-hook-trust`.

Residual risk: a trusted Claude Code hook runs with the user's permissions during Claude Code runs. Trusting a repository means trusting its hooks; the trust prompt lists each hook command.

### MCP servers

- Claude Code runs with `--strict-mcp-config` and `--disable-slash-commands`, so a project's `.mcp.json` is not connected.
- Codex loads a project's `.codex/` layers (config, MCP servers, hooks, rules) only for projects Codex itself trusts ([Codex advanced configuration](https://developers.openai.com/codex/config-advanced), [Codex MCP](https://developers.openai.com/codex/mcp)). JAMNIK never passes `--trust`, and a run's worktree is a new path under `$JAMNIK_HOME/worktrees`. Whether Codex inherits trust from the origin repository for a git worktree is not stated in the documentation, so JAMNIK does not rely on it: the trust hash and rule 4 cover `.codex/` either way.
- `.mcp.json` and `.codex/config.toml` are still in the trust hash, and the trust prompt lists them as present but not loaded. A change to them makes the repository `changed`. This is conservative: the files are not loaded today, but a CLI upgrade could change that.
- With `--user-tools`, the agent gets the user's own MCP servers and Codex config. Those are the user's configuration, not the repository's.

### Text from pull requests

Anyone who can open or comment on a pull request can write to the user's screen and, on request, to a model prompt. Descriptions, comments, and check names render as plain text. A comment becomes a task only as a draft the user reads and starts. The model review has no tools, so an instruction hidden in a diff can only produce a wrong opinion, and that opinion neither changes the readiness nor is posted. Residual risk: a user who starts a "Prepare a fix" task without reading it hands the comment's text to an agent, which then works under the limits of any run.

### Project configuration

| File | Read by | Control |
| --- | --- | --- |
| `.claude/settings.json`, `.claude/settings.local.json` | Claude Code: hooks, permissions, environment | Trust hash, rule 4, deny rules |
| `.claude/agents/`, `.claude/skills/`, `.claude/commands/` | Claude Code: subagents, skills, commands | Trust hash, rule 4, deny rules; JAMNIK passes `--disable-slash-commands` |
| `.mcp.json` | Claude Code | `--strict-mcp-config`, trust hash |
| `.codex/config.toml`, `.codex/hooks.json`, `.codex/rules/` | Codex, for projects Codex trusts | JAMNIK never asks Codex to trust a folder; trust hash, rule 4 |
| `AGENTS.md`, `CLAUDE.md` | Agents and the compiler, as instructions | Listed in the trust prompt; treated as data in the compile prompt (see SECURITY.md) |
| `Makefile`, `justfile`, `package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod` | JAMNIK, to find check commands | Only trusted commands run |
| `.git/config`, `.gitattributes` | git | Hooks, fsmonitor, external diff, and textconv are off in JAMNIK's git calls |

Provider CLI arguments are checked before every launch (`providers.check_argv`). JAMNIK refuses to start a CLI with flags that skip permissions, hook trust, or the sandbox (any `--dangerously-*` flag), replace settings sources, trust a folder, or select a profile, and it allows only a fixed set of `-c` keys. Agents and model backends start provider processes only through `providers.launch`.

### Environment inheritance

| Child process | Environment |
| --- | --- |
| Agent CLI (`claude`, `codex`) | The user's environment plus `JAMNIK_INNER=1` (`providers.agent_env`), with a `TMPDIR` of the session's own. The CLI needs it to authenticate. |
| Commands the agent runs | Whatever the CLI passes. With an API key in the environment, the agent's own commands can read it. |
| Check commands run by JAMNIK | The user's environment without provider credential variables (`providers.check_env`, `providers.CREDENTIAL_ENV`) |
| JAMNIK's git calls | The user's environment, with hooks, fsmonitor, external diff, and textconv off |

Analysis:

- Provider keys are kept out of repository checks; `tests/test_provider_compliance.py` runs a real check that prints its environment and fails if a credential variable reaches it.
- Other secrets in the environment (cloud credentials, `GITHUB_TOKEN`) do reach check commands. JAMNIK cannot tell which of them a build needs. Recommendation: start JAMNIK from an environment without unrelated secrets.
- Variables that change how interpreters load code (`NODE_OPTIONS`, `PYTHONPATH`, `LD_PRELOAD`, `DYLD_*`) come from the user's own environment, not from the repository. JAMNIK passes them on unchanged; it does not add any.
- `.envrc` (direnv) is a shell hook. JAMNIK starts processes without a shell, so a repository's `.envrc` is never loaded by JAMNIK. JAMNIK also never reads it (it is on the secret list).
- Recommendation for users: sign in through the CLI's own login flow rather than an API key variable. The credential then stays in the CLI's store and does not reach commands the agent runs ([PRIVACY.md](PRIVACY.md)).

### Verification runs code the agent wrote

Inside a run, JAMNIK runs the trusted check commands in the run's worktree. The command is trusted, but the code it executes (tests, build scripts) may have been changed by the agent.

On macOS, every check runs under a Seatbelt profile ([ADR 0017](adr/0017-check-sandbox.md), `src/jamnik/sandbox.py`): no network except localhost, writes only inside the checked tree, a private temporary directory, and package-manager caches, never into `.git`, agent configuration, or JAMNIK's store, no reads of credential locations, and no app launching. `tests/test_sandbox.py` runs real checks that try each of these.

#### Sandbox review (2026-12-22)

Each vector was tried with a real process under the profile, on macOS 27.2.1. "Before" is the profile of ADR 0017 as first committed (`69ebd48`); "after" is the current one. Each "after" row has a test in `tests/test_sandbox.py` or `tests/test_loop.py` that fails when its safeguard is removed.

| Vector | Before | After |
| --- | --- | --- |
| Write outside the tree, into `.git`, agent configuration, the store | denied | denied |
| Write through a symlink or a hard link in the tree to a file outside it | denied | denied |
| Rename `.git` | denied | denied |
| Network other than localhost | denied | denied |
| Start an app through LaunchServices (`open`) | denied | denied |
| Read the clipboard (`pbpaste`) | **allowed** | denied (pasteboard service) |
| Query the keychain through the security daemon | **allowed** | denied (`security list-keychains` fails) |
| Read shell history, app data, documents, other projects in the home directory | **allowed** | denied: only toolchains, caches, tool configuration, the tree, and its origin repository are readable |
| A background process changes the tree after the verdict | **allowed** | the check's process group is killed when it ends or times out; a process that escaped the group is caught because the run records the git tree it verified and refuses to commit or `take` a different one |
| Read what the user types (`stdin`), prompt on the terminal (`/dev/tty`, for example `sudo`) | **allowed** | checks start in a new session with no stdin and no controlling terminal |
| Print a secret from the environment into the output, which reaches the agent's fix prompt | **allowed** | values of secret-named variables and recognisable tokens are masked in stored output (`providers.redact`) |
| Rewrite xcrun's lookup cache (`xcrun_db` in the user's temporary directory), which decides what `/usr/bin/make`, `git`, and `clang` run outside the sandbox | denied | denied. Apple's shims print `couldn't create cache file ... Operation not permitted` and still run the tool, so that message alone is not read as a sandbox denial (found in CI on 2026-12-22, where it turned failing `make` checks into `inconclusive`) |

The behavior inventory (ADR 0022) runs the trusted test command once more, narrowed to the changed test modules, in a temporary git worktree of HEAD under JAMNIK's store with the agent's changed test files copied in. It runs under the same profile, rooted at that worktree, so it executes nothing a check in the run's worktree could not. A copy whose directory resolves outside the worktree (a link committed at HEAD) is skipped. The worktree is removed afterwards (`tests/test_behavior.py`). Narrowed runs whose output is read add the runner's print-only flags (`runners.Runner.report_args`, for pytest `-q --tb=no -rfE`); they come from the table in code, never from the repository or the agent, and the narrowing checks are unchanged (`tests/test_runners.py`).

Why reads matter: a check's output tail is stored and goes into the agent's fix prompt, so whatever a check can read can reach a model provider.

The real toolchains still pass under the current profile: JAMNIK's ruff, pyright, and pytest; the desktop's vitest and `tsc`; and `cargo clippy`, for a repository in `/tmp` and one in `~/Code`. Dotfile managers' links in `~/.config` are followed to their targets only.

What remains:

- On Linux and Windows, and inside another sandbox, checks run with the user's permissions. The evidence records `sandbox: none`, `jamnik verify` and `jamnik doctor` say so, and `JAMNIK_CHECK_SANDBOX=require` refuses such checks.
- The profile allows everything it does not name (processes, most system services). It is a boundary around the network, the file system, the clipboard, the keychain, and app launching, not a full process sandbox.
- A process that leaves its process group survives the check. It stays confined, and the verified-tree check stops its changes from reaching a commit or your tree, but it can keep running until the worktree is removed.
- Masking covers secret-named variables and known token formats. A secret under an innocent name (`DATABASE_URL` with a password) can still appear in output.
- A check needing a file elsewhere in your home directory (a sibling project, a tool installed in an unusual place) fails with `Operation not permitted`; the verdict is `inconclusive` and names `JAMNIK_CHECK_SANDBOX=off`. A run with an inconclusive repository check ends `inconclusive`, never `verified`.
- Package-manager caches are writable, so a check can plant a cache entry that a later build uses.
- `JAMNIK_CHECK_SANDBOX=off` removes the sandbox for checks that need the network.

Review the trust prompt, and use JAMNIK on repositories you would build by hand.

### What an agent can read

What an agent reads goes to the model provider. A question, a review, or a plan runs in the user's checkout (ADR 0029), which also holds ignored files, among them `.env`. JAMNIK's limits differ by CLI (ADR 0031, `guard.py`):

| | Codex | Claude Code |
| --- | --- | --- |
| Level shown to the user | Enforced by the operating system, tested before the first session | Rules of the CLI, not verified by JAMNIK |
| Files named like secrets (`guard.SECRET_FILES`) | Denied to every command and file tool, by copy, hard link, or program too | `Read` deny rules. The CLI applies them to its search tools and to file commands it recognizes in Bash. A program that opens the file itself is not covered |
| Home directory, other projects, sign-ins, JAMNIK's store | Not readable, except developer tools, package caches, and the user's skill folders (`guard.skill_folders`), without files in them named like secrets | Reading is allowed in the workspace only; credential folders are denied. Same gap |
| Edits in a read-only run | Denied by the sandbox | No Edit or Write tool, both denied, permission mode `default` |
| Agent configuration and `.git` in a run that edits | Not writable | Edit deny rules (`agents.PROTECTED_EDITS`) |
| Network for the agent's commands | Denied by the sandbox | Not limited by JAMNIK |
| Variables named like secrets | Not passed to commands (`shell_environment_policy`) | Passed |
| Project's agent configuration | Needs trust, as in every run | Same |

When Codex's test fails, no session starts. `JAMNIK_AGENT_GUARD=off` switches the guard off, and `--user-tools` removes the promise: the user's MCP servers run outside any sandbox. In both cases JAMNIK says the agent is not protected.

A picture the user attaches is copied to `attachments/` in JAMNIK's store, under a name made from its content. Its type is read from its first bytes. A message refers to it by that id, and Core refuses an id that is not of that form, so a client cannot name another file (`tests/test_help.py`). The CLI itself reads the copy; the agent's commands cannot.

The app opens files in an editor only inside the repository or a run's copy of it, by path, without a shell (`editor.py`). Dropped files reach the page as content: Tauri's own drop handler, which hands over paths, is off.

The terminal in the app (ADR 0038) is a shell with all your rights, and none of the above applies to it. Only the window can reach it (`desktop/src-tauri/src/terminal.rs`). Core, agents, and MCP clients have no method for it. The page that types into it runs the app's own scripts only (content security policy) and draws what agents and repositories wrote as text.

What remains readable at every level:

- a secret in a file with an ordinary name, in the git history, or in the repository's `.git/config`, such as a token in a remote's address;
- a secret file that already has a second, ordinary name through a hard link: the sandbox judges the name a program opens;
- `/private/tmp` on macOS, which Codex's own minimal set includes.

Codex's own program has to be readable inside its sandbox. JAMNIK allows that file, or its npm package, and not the folder it lies in, which can be `~/bin`.

A session that may edit can also write to package caches and to a temporary directory. JAMNIK gives each session a directory of its own as `$TMPDIR` and deletes it afterwards, so what other programs keep in the user's is not readable (`providers.launch`).

Codex can save the user's shell, exported variables included, to a file that each command loads. JAMNIK switches that off (`features.shell_snapshot=false`): the variables named like secrets would come back that way, and the profile, which keeps the file closed, made `sh` on Linux end before the command ran.

`tests/test_guard_attacks.py` tries 28 ways around the profile, for a session that reads and one that edits: links, renames, copies through git, programs, children left behind, other programs' variables, `launchd`, AppleScript, local sockets and ports, the clipboard, git hooks and settings. On 2026-12-22 none worked on macOS 27.2 or on Debian 13 with bubblewrap. The test also states the known gap, the hard link, and fails if it closes. A list of attacks that failed is not a proof that no other works.

### The copy a change starts from

A change gets your uncommitted files through a commit on the run's own branch (ADR 0032). Files with secret-looking names are left out of that commit, so they reach neither the worktree nor git's object store. `--at` checks out another commit: its agent configuration must match what you trusted, compared before anything runs, and names that start with `-` are refused before git sees them.

JAMNIK compares the uncommitted files before and after a read-only turn and names any that changed. That is a notice, not a barrier.

How this was checked: the Codex column with Codex CLI 0.179.0 on macOS and a scripted server in place of the model (`tests/test_codex_contract.py`), and the same tests on Linux, where CI runs them with a pinned Codex CLI. The Claude Code column rests on the provider's documentation.

### Stopping an agent in the middle of a turn

`providers.launch` reads the agent's output as it is written. When a budget is reached it sends SIGTERM and, after five seconds, SIGKILL. The process stays in JAMNIK's process group, so canceling a run still reaches it. The argument checks run before the process starts, as before. A turn stopped this way leaves the files it already wrote in the run's worktree; nothing is committed or taken from it without the usual checks.

### Git local configuration

`.git/config` is not part of a clone, so a hostile repository cannot set it remotely. A malicious `.gitattributes` can name a filter or diff driver, but the driver must be defined in git configuration. JAMNIK's git calls also pass `--no-ext-diff --no-textconv` for diffs. Clean and smudge filters already defined in the user's global git configuration still run on checkout, as they do for any git command the user runs.

## Static tests and runtime enforcement

The static scans in `tests/test_provider_compliance.py` (forbidden strings in shipped code) stay, but each boundary above is also checked by running the code:

- a real check command, a real git hook, and a real fsmonitor that would leave a marker file;
- the fake agent CLI writing configuration into its worktree, then the run failing before the next turn;
- the provider launcher refusing arguments, with the process never started;
- the Core protocol refusing `runs.start` until `trust.grant`.

Except for `tests/test_codex_contract.py`, tests run against fake agent CLIs. They prove what JAMNIK does with its own processes. They do not prove how a given version of Claude Code or Codex behaves; those statements rest on the providers' documentation, cited above.
