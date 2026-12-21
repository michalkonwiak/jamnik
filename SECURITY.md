# Security

## Threat model

JAMNIK reads a repository and sends parts of it to a model through an agent CLI. The repository may contain secrets, and it may contain text written to manipulate a model (prompt injection), for example in a dependency's README or an issue pasted into a file.

## What JAMNIK does

- It never reads files whose path looks like a secret. The list is `.env*`, `.envrc`, `.npmrc`, `.netrc`, `.pypirc`, `.pgpass`, `.htpasswd`, `.dockercfg`, `kubeconfig`, SSH keys (`id_rsa`, `id_ed25519`, and the others), files ending in `.pem`, `.key`, `.p12`, `.pfx`, `.keystore`, `.jks`, `.tfvars`, or `.tfstate`, and names with a `secret`, `secrets`, `credential`, or `credentials` segment. Matching files do not appear in the file list, the map, the facts, or the uncommitted-changes fact (`repo.SECRET`, checked in `tests/test_repo.py`).
- It never follows a link out of the repository. A symlinked `CLAUDE.md` that points at `~/.aws/credentials` is not listed and not read.
- The compile call has no tools. Claude runs with `--tools "" --strict-mcp-config`. The CLI's init event under those flags lists no tools and no MCP servers. Codex runs in a `read-only` sandbox. Both run in an empty temporary directory. Injected text can distort the spec, but it cannot run a command, read another file, or send data out.
- Repository content is wrapped in tags (`<repo_map>`, `<facts>`, `<agent_docs>`), and the instructions say it is data. That lowers the risk but does not remove it. The real defense is the missing tools.
- Grounding limits what injected text can achieve. A stated requirement must quote at least two consecutive words of the user's own request. Grounding proves the user wrote the quoted words. It cannot prove the requirement's paraphrase is faithful to them, so the rendered spec prints each quote next to its requirement. A repository requirement must cite a fact, and agent docs (`AGENTS.md`, `CLAUDE.md`) are a fact source, so whoever controls those files can add one. Injected text can also add assumptions, files, and criteria. Read the spec before you run it. `jamnik run` shows it and asks first.
- Data stays local. Compile history and the outline cache live in SQLite under `~/.local/state/jamnik` (or `$JAMNIK_HOME`). Nothing is sent anywhere except the compile prompt, to the CLI you chose.
- History is keyed by repository root. No query reads across repositories.
- The hook never blocks a prompt, and it cannot fail a session. Errors go to stderr.

## What JAMNIK does not do

- It does not sandbox an interactive agent session (`jamnik run` without `--headless`). That agent runs with its own permissions.
- In a headless run, the agent works in a separate git worktree. Codex runs with its `workspace-write` sandbox and no approval prompts. Claude runs with `acceptEdits` and may run only the repository's own check commands through Bash. Neither agent loads your own MCP servers, skills, or Codex config unless you pass `--user-tools`, so a headless agent cannot reach the services those connect to. The run commits to its own branch and never merges; `jamnik runs take` applies it to your tree as uncommitted edits. Secret-looking files and dependency directories are left out of the commit and of the diff a reviewer sees.
- It does not scan file contents for secrets. Outlines hold symbol names, parameter names, and type annotations, never default values or assigned values. `tests/test_repo.py` checks the default-value case. A secret in a file that is not secret-named can still reach the model if you ask the agent to read that file.

## Memory stores your answers locally

Answers to compiler questions and facts added with `jamnik memory add` are stored in the local SQLite file. A claim that looks like a credential is refused. Memories from one repository never appear in another repository's compiles; `--user` memories appear in all of them. `jamnik memory forget` takes a memory out of use, but the audit log keeps its text. Delete `$JAMNIK_HOME/jamnik.db` to erase everything.

## Verification runs repository commands

`jamnik verify` executes the repository's own commands: the `test`, `lint`, `typecheck`, and `check` commands detected from `Makefile`, `justfile`, `package.json`, `pyproject.toml`, `Cargo.toml`, and `go.mod`, plus criterion commands that match one of them. Those are the same commands you would run by hand, and they can do anything a build script can. Run `verify` only in repositories whose build files you trust. It runs no command the repository does not define, uses no shell (so a spec cannot chain `&&` or `;`), and never sends output to a model. Output tails are stored in the local SQLite file. A secret-looking untracked file adds only its path to the diff hash, never its contents.

## Reporting

Open a private security advisory on the GitHub repository.
