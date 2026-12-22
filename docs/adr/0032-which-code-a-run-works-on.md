# 0032. A run says which code it works on, and a change starts from yours

Status: accepted, 2026-12-22. Amends [ADR 0008](0008-headless-loop-orchestrator-owns-proof.md): the base of a run is no longer always `HEAD`.

## Context

A question read the checkout with its uncommitted files. A change started from the last commit, with a warning that uncommitted files were left out. So "is this right?" and "then fix it" looked at two versions of the code, and a user in the middle of work got a change against code they no longer had.

## Decision

1. **Every run records its tree** (`tree.Tree`): the kind, the commit, the branch or commit asked for, the uncommitted files in it, and those left out. The CLI and the app show it before the agent starts.

| Kind | Used for | Where the agent works |
| --- | --- | --- |
| `live` | A question, a plan, a review, the checks | Your checkout, as it is |
| `snapshot` | A change | A worktree of the last commit plus your uncommitted files |
| `commit` | Any run with `--at <branch or commit>` | A worktree of that commit |

2. **A snapshot is a commit that no branch of yours holds.** JAMNIK writes your files through a throwaway index and commits that tree on the run's own branch, so your index, `HEAD`, branches, and stash stay as they are. The run's diff is the agent's work alone, and `jamnik runs take` applies it on top of your edits, all of it or nothing.
3. **Files that look like secrets are left out and named.** So are new files over 5 MB. Copying a secret into a git object would keep it after the run.
4. **An existing worktree is a checkout like any other.** Open it as a project, or pass `-C`. Trust and remembered facts belong to the repository, not to one of its worktrees.
5. **Another commit has to be as trusted as the checkout.** Its agent configuration is compared before anything runs, and a worktree that fails is removed again.
6. **A change that builds on an answer hears what moved since.** JAMNIK compares the commit and the uncommitted files and names the ones that differ.

## Consequences

- A change can build on half-finished work, so its checks can fail because of that work. The lazy baseline (ADR 0024) runs a failing check on the snapshot too, and says when it failed before the agent started.
- Snapshot objects stay in `.git` until git collects them. They hold what the working files held, minus the files left out.
- What counts as changed is a file's time and size. A file rewritten with the same content is named too.
- Submodules and files git ignores are not in a snapshot, as in any worktree.
