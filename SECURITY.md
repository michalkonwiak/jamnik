# Security

## Threat model

JAMNIK reads a repository and sends parts of it to a model through an agent CLI. The repository may contain secrets, and it may contain text written to manipulate a model (prompt injection), for example in a dependency's README or an issue pasted into a file.

## What JAMNIK does

- It never reads files whose path looks like a secret: `.env` and `.env.*`, `*.pem`, `*.key`, `id_rsa*`, names containing `secret` or `credentials`, `.npmrc`, and `.netrc`. They do not appear in the file list, the map, or the facts. `tests/test_repo.py` checks this.
- The compile call has no tools. Claude runs with `--tools ""`, and Codex runs in a `read-only` sandbox. Both run in an empty temporary directory. Injected text can distort the spec, but it cannot run a command, read another file, or send data out.
- Repository content is wrapped in tags (`<repo_map>`, `<facts>`, `<agent_docs>`), and the instructions say it is data. That lowers the risk but does not remove it. The real defense is the missing tools.
- Grounding limits what injected text can achieve. A stated requirement must quote the user's own request, so injected text elsewhere cannot add one. A repository requirement must cite a fact, and agent docs (`AGENTS.md`, `CLAUDE.md`) are a fact source, so whoever controls those files can add one. Injected text can also add assumptions, files, and criteria. Read the spec before you run it. `jamnik run` shows it and asks first.
- Data stays local. Compile history and the outline cache live in SQLite under `~/.local/state/jamnik` (or `$JAMNIK_HOME`). Nothing is sent anywhere except the compile prompt, to the CLI you chose.
- History is keyed by repository root. No query reads across repositories.
- The hook never blocks a prompt, and it cannot fail a session. Errors go to stderr.

## What JAMNIK does not do

- It does not sandbox the agent that executes the spec. That agent runs with its own permissions.
- It does not scan file contents for secrets. Outlines hold symbol names, parameter names, and type annotations, never default values or assigned values. `tests/test_repo.py` checks the default-value case. A secret in a file that is not secret-named can still reach the model if you ask the agent to read that file.

## Reporting

Open a private security advisory on the GitHub repository.
