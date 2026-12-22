# Security

## Threat model

JAMNIK reads a repository and sends parts of it to a model through an agent CLI. The repository may contain secrets, and it may contain text written to manipulate a model (prompt injection), for example in a dependency's README or an issue pasted into a file.

## What JAMNIK does

- It never reads files whose path looks like a secret. The list is `.env*`, `.envrc`, `.npmrc`, `.netrc`, `.pypirc`, `.pgpass`, `.htpasswd`, `.dockercfg`, `kubeconfig`, SSH keys (`id_rsa`, `id_ed25519`, and the others), files ending in `.pem`, `.key`, `.p12`, `.pfx`, `.keystore`, `.jks`, `.tfvars`, or `.tfstate`, and names with a `secret`, `secrets`, `credential`, or `credentials` segment. Matching files do not appear in the file list, the map, the facts, or the uncommitted-changes fact (`repo.SECRET`, checked in `tests/test_repo.py`).
- It never follows a link out of the repository. A symlinked `CLAUDE.md` that points at `~/.aws/credentials` is not listed and not read.
- The compile call has no tools. Claude runs with `--tools "" --strict-mcp-config`. The CLI's init event under those flags lists no tools and no MCP servers. Codex runs in a `read-only` sandbox. Both run in an empty temporary directory. Injected text can distort the spec, but it cannot run a command, read another file, or send data out.
- Repository content is wrapped in tags (`<repo_map>`, `<facts>`, `<agent_docs>`), and the instructions say it is data. That lowers the risk but does not remove it. The real defense is the missing tools.
- Grounding limits what injected text can achieve. A stated requirement must quote at least two consecutive words of the user's own request. Grounding proves the user wrote the quoted words. It cannot prove the requirement's paraphrase is faithful to them, so the rendered spec prints each quote next to its requirement. A repository requirement must cite a fact, and agent docs (`AGENTS.md`, `CLAUDE.md`) are a fact source, so whoever controls those files can add one. Injected text can also add assumptions, files, and criteria. Read the spec before you run it. `jamnik run` shows it and asks first.
- Data stays local. Compile history and the outline cache live in SQLite under `~/.local/state/jamnik` (or `$JAMNIK_HOME`). The directory is readable only by you (`0700`, database `0600`), and JAMNIK resets these permissions on every open. Nothing is sent anywhere except the compile prompt, to the CLI you chose. JAMNIK's own code opens no network connection ([PRIVACY](docs/PRIVACY.md)).
- It never touches provider credentials. The agent CLIs sign in through their own flows. JAMNIK does not read their credential stores, and it passes the CLI your environment unchanged ([ADR 0012](docs/adr/0012-provider-access-boundary.md), enforced by `tests/test_provider_compliance.py`).
- History is keyed by repository root. No query reads across repositories.
- The hook never blocks a prompt, and it cannot fail a session. Errors go to stderr.

## What JAMNIK does not do

- It does not sandbox an interactive agent session (`jamnik run` without `--headless`). That agent runs with its own permissions.
- In a headless run, the agent works in a separate git worktree. Codex runs with its `workspace-write` sandbox and no approval prompts. Claude runs with `acceptEdits` and may run only the repository's own check commands through Bash. Neither agent loads your own MCP servers, skills, or Codex config unless you pass `--user-tools`, so a headless agent cannot reach the services those connect to. The run commits to its own branch and never merges; `jamnik runs take` applies it to your tree as uncommitted edits. Secret-looking files and dependency directories are left out of the commit and of the diff a reviewer sees.
- It does not scan file contents for secrets. Outlines hold symbol names, parameter names, and type annotations, never default values or assigned values. `tests/test_repo.py` checks the default-value case. A secret in a file that is not secret-named can still reach the model if you ask the agent to read that file.

## The desktop app

- The app opens no network port. It runs `jamnik serve` as a child process and exchanges JSON-RPC messages over its stdin and stdout ([ADR 0011](docs/adr/0011-desktop-shell-over-a-local-core-protocol.md)).
- The web view can call only three shell commands (call Core, read Core's status, restart Core), and the shell forwards only the methods Core defines. Its Tauri capabilities are limited to the folder picker, window dragging, and the window theme (`desktop/src-tauri/capabilities/default.json`).
- The content security policy allows scripts, fonts, and images from the app bundle only (plus inline styles), and connections only to the shell's IPC.
- Every rule (what is ready, what a run may do, which files a diff may show) is enforced in Core, so the app cannot bypass a check the command line applies. The diff view filters secret-looking files the same way staging does.
- The build is not code-signed or notarized yet. Build it from source, or verify a release's checksum, until signed builds are published.

## Memory stores your answers locally

Answers to compiler questions and facts added with `jamnik memory add` are stored in the local SQLite file. A claim that looks like a credential is refused. Memories from one repository never appear in another repository's compiles; `--user` memories appear in all of them. `jamnik memory forget` takes a memory out of use, but the audit log keeps its text. Delete `$JAMNIK_HOME/jamnik.db` to erase everything.

## Workspace trust

JAMNIK runs nothing from a repository you have not trusted. Reading a repository and compiling a spec run none of its code and need no trust. Verification and headless runs need it.

- `jamnik trust` lists what the repository can run (check commands, Claude Code hooks and permissions, MCP servers, Codex project files, agent instructions), then asks. The default answer is no. The desktop app shows the same list.
- Trust records the check commands and a hash of everything under `.claude/` and `.codex/` and of `.mcp.json`. A new check command or any change there, for example after a pull, means you have to trust the repository again.
- Inside a run, JAMNIK runs only the check commands you trusted, and it stops the run if the agent writes agent configuration into its worktree. An agent therefore cannot add a hook for its next turn or a command for JAMNIK to run outside its sandbox.
- JAMNIK's own git commands run with git hooks, fsmonitor, external diff drivers, and textconv turned off.
- A refused operation exits with code 3 in the CLI and fails the run with the `untrusted` kind.

The full analysis, including the risks that remain, is in [docs/SECURITY-MODEL.md](docs/SECURITY-MODEL.md) and [ADR 0015](docs/adr/0015-workspace-trust.md).

## Verification runs repository commands

`jamnik verify` executes the repository's own commands: the `test`, `lint`, `typecheck`, and `check` commands detected from `Makefile`, `justfile`, `package.json`, `pyproject.toml`, `Cargo.toml`, and `go.mod`, plus criterion commands that match one of them. Those are the same commands you would run by hand, and they can do anything a build script can. It runs them only in repositories you trusted, and only the commands that were there when you trusted it. Those commands run without the provider credential variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `CODEX_API_KEY`, and the others in `providers.CREDENTIAL_ENV`), so repository code cannot read your model keys from the environment. Commands the agent itself runs inherit the CLI's environment. In a Claude Code run, the repository's `.claude/settings.json` hooks also run; the trust prompt lists them. Inside a run, the check commands execute code the agent may have changed. On macOS they run in a sandbox with no network except localhost, writes only inside the checked tree, its temporary directory, and package-manager caches, and no access to credential locations (ADR 0017). On other systems they run with your permissions; `jamnik doctor` says which applies (docs/SECURITY-MODEL.md). It runs no command the repository does not define, uses no shell (so a spec cannot chain `&&` or `;`), and never sends output to a model. Output tails are stored in the local SQLite file. A secret-looking untracked file adds only its path to the diff hash, never its contents.

## Reporting a vulnerability

Please report security issues privately through [GitHub's private vulnerability reporting](https://github.com/michalkonwiak/jamnik/security/advisories/new). Do not open a public issue.

Include what an attacker could do, the steps to reproduce it, and the version (`jamnik --version`). When a fix is released, the advisory is published with credit to you unless you prefer otherwise.

## Supported versions

JAMNIK is pre-release. Fixes go to the latest commit on `main` and the latest release only.
