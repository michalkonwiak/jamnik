# 0026. Git work in the user's checkout

Status: accepted, 2026-12-22

## Context

A run ends with a change in the user's checkout, uncommitted. To finish the task the user had to leave JAMNIK to read the diff, commit, and push. JAMNIK also had a rule that its git calls never run repository hooks, which is right for its own bookkeeping but would silently skip a team's checks on the user's own commit.

## Decision

1. **A small set of operations, in Core (`vcs.py`):** status, diff, stage and unstage by file or hunk, commit, history, branches, fast-forward pull, fetch, push. Not a git client. Discarding work, force push, history rewriting, and resolving a merge or a rebase stay with git tools, because each can lose work.
2. **Act only on what was shown.** A commit names the staged content the user saw, a hunk names its diff, and a push names the commit, the remote, its URL, and the branch the user confirmed. When any of them moved, Core refuses. This matters because agents and terminals change the same checkout.
3. **Publishing is a separate, confirmed step.** No operation pushes as a side effect. The confirmation shows the target URL and the commits, and says when the target is the default branch.
4. **Hooks run when the user asks, with trust.** The app offers the repository's commit and pre-push hooks, on by default, and says they run outside the check sandbox. Core runs them only in a trusted repository, without provider credentials in the environment, and refuses while a file next to a hook inside the work tree has uncommitted changes: an agent may have written it.
5. **Secrets stay out.** A secret-looking file is listed by name and never shown or staged. A commit whose added lines contain a recognizable token or private key is refused. The user can still do either with git.
6. **Commit messages are proposed without a model.** The proposal is the request behind the taken run whose files are staged, or a line naming the staged files, in the style of the recent history.
7. **git signs the user in.** JAMNIK calls `git fetch` and `git push` with the user's own git configuration, reads no credential, and turns off terminal prompts so a missing sign-in fails instead of hanging.

## Amendment, 2026-12-22: discard, with a way back

Discarding a file's changes is a daily step, and without it the user had to leave the app. It is in now, on two conditions. Only unstaged changes are discarded, so what is staged stays. And nothing is lost: before a file changes, its content goes into a commit under `refs/jamnik/discarded/<time>`, with the index it was made against as the parent. `git.put_back` writes it back and deletes the ref. It refuses when the file has changes of its own or its staged version is a different one. Secret-looking files, conflicts, and nested repositories are refused. The refs stay until they are put back; the app lists the latest 20. An ordinary push does not send them, `git push --mirror` does.

## Consequences

- The path from a request to a pushed branch stays in one window.
- A hook that needs a terminal does not work from the app; the user can commit without hooks or in a terminal.
- `.git/hooks` and a hooks directory outside the work tree are not covered by the uncommitted-changes check. Repositories cannot ship either, and trust covers the rest.
- Tested through the Core protocol on real git repositories with a remote on disk (`tests/test_vcs.py`). Removing each of ten safeguards made a test fail. A push over the network has not been run.
