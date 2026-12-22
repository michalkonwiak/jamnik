# Glossary

Each term has one meaning in code and docs.

**Request.** What the user typed, verbatim. `TaskSpec.raw`.

**Mode.** What a request gets: ask, investigate, plan, review, implement, verify, or autopilot. It decides where the agent works, what it may do, and what counts as a result (ADR 0029).

**Route.** The mode `intent.route` reads from a request, with the reason. The user can choose another.

**Read-only run.** A run in ask, investigate, plan, or review. The agent reads the checkout and changes nothing, and its reply is the result.

**Tree.** The version of the code a run works on: your checkout as it is (live), a copy with your uncommitted files (snapshot), or another commit (ADR 0032).

**Budget.** The tokens a run may process before JAMNIK stops it. JAMNIK's own figure, proposed with its reasons or chosen by the user (ADR 0034). Not a limit of a plan.

**Conversation.** What an agent session holds. Every model call reads all of it again. Its size is a different figure from the tokens processed.

**Help level.** How much JAMNIK adds to a request: direct, enhance, or spec. The app shows autopilot, a mode, as the fourth step (ADR 0037).

**Basis.** The finished run a new run builds on. It goes on from its conversation or gets its text (ADR 0035, 0037).

**Compile.** Turning a request into a `TaskSpec`. A compile is offline (no model) or model-backed.

**TaskSpec.** The typed intermediate representation of one request. Defined in `ir.py`.

**Draft.** The model's proposal for a spec, before grounding. It is never shown to the agent.

**Grounding.** Checking each Draft claim against the request, the answers, and the repository. A claim that fails becomes an assumption or is dropped.

**Origin.** Where a requirement comes from: `stated` (quoted from the request), `answered` (from an answer to a compiler question), or `repo` (a repository fact).

**Requirement.** Something the work must satisfy, with an origin.

**Assumption.** Something the compiler inferred and the user has not confirmed. It is shown, never enforced.

**Question.** A blocking ambiguity. The spec is not ready until every question is answered.

**Fact.** A claim about the repository with its source (`pyproject.toml`, `Makefile:12`, `git status`).

**Doc section.** One heading and its prose from a project doc, such as `docs/pricing.md` "Young drivers". The compiler sends the sections relevant to a request as facts `D1`, `D2`, ... so business rules can ground constraints.

**Acceptance criterion.** A checkable statement with a check: a command to run, a test to add, or an observation.

**Definition of Done.** The policy-defined finish line for a task kind: criteria met with proof, repository checks passing, and a diff limited to scope.

**Diagnostic.** A compiler message with a stable code (J000 to J008) that records what grounding changed.

**Policy.** The tables in `policy.py` that decide kind, risk, workflow, and Definition of Done.

**Backend.** An agent CLI that answers the compile call (`claude` or `codex`).

**Target.** The agent a spec is rendered for (`claude`, `codex`, or `markdown`).

**Hook.** The Claude Code `UserPromptSubmit` command that compiles each prompt.

**Verdict.** The result of one verification check: `confirmed` or `refuted` from an exit code or git, or `inconclusive` with the reason a check could not decide.

**Headless run.** `jamnik run --headless`: the agent executes a spec in a git worktree, `verify` checks it, refuted checks go back to the same session, and the result is committed to the run's branch.

**Fix round.** One resumed agent turn that receives only the refuted checks (or review findings) and their output.

**Checkpoint.** The `RunState` saved after each phase of a headless run, so `--resume` continues from there.

**Memory.** A fact JAMNIK learned from the user: a `candidate` until it is confirmed, then cited in compiles as `M1`, `M2`, ....

**Stale memory.** A memory whose source file changed since it was pinned, or that names a path, command, or identifier the repository no longer has. It is left out of compiles until it is re-pinned.

**Evidence bundle.** What `jamnik verify` records: the commands it ran with exit codes and output tails, the verdicts, HEAD, and a hash of the diff.

**Workspace trust.** The user's consent for one repository: its check commands and agent configuration as they were when trusted. Nothing from an untrusted or changed repository runs (ADR 0015).

**Check sandbox.** The OS confinement a check command runs in, recorded per run as `sandbox` (`macos-seatbelt` or `none`). `none` means the check ran with the user's full permissions (ADR 0017).

**Verified tree.** The git tree of a run's worktree right after its last verification. A run commits, and `take` applies, only that tree.

**Test selection.** The test files that depend on a change, found through imports. `verify` runs them first when the full suite is slow; only their failure is final, and a pass still needs the full suite (ADR 0018).

**Bundled Core.** The Python runtime and JAMNIK Core inside the macOS app (`Resources/core`), built by `scripts/bundle_core.py`. The app uses it unless `JAMNIK_CORE` names another Core (ADR 0019).

**Verified delegation.** JAMNIK's product: a task handed to an agent comes back as a change in its own worktree, with a verdict decided by the repository's checks and the evidence, kept out of your branch until you take it (ADR 0020).

**Silent failure.** A benchmark trial that reported done while the hidden tests or the original suite failed. For a prompt-only arm, done means the agent ended with a change; for the loop, a `verified` verdict. `done_precision` is the share of done reports whose tests passed.

**Project rules.** What a repository declares in `jamnik.toml` and `verify` checks by code on every agent change: protected paths, paths that need approval, import boundaries, change-size limits, and required quality gates (`rules.py`, ADR 0021). They are read from the trusted origin repository, not from a run's worktree.

**Tests intact.** The default project rule about a change that removes, skips, or edits tests that existed before it. JAMNIK runs the old version of the test file against the new code: if it still passes, the change hid nothing (a test was replaced by a stronger one); if it fails, a removed or skipped test refutes the change and an edited one waits for the user (`Tests-edited`). It catches a change that turns the suite green by weakening it.

**No-progress stop.** The end of a headless run's fix turns when the last turn changed no file, or left the same checks refuted with the same output. The run ends `refuted` instead of spending another turn.

**Old tests on new code.** The check behind `Tests-intact` and `Tests-edited`: the HEAD version of a changed test file, run against the agent's code with the trusted test command.

**Behavior delta.** What a change did to the software's behavior, as tests show it: added (the change's tests fail on the code before it), changed and removed (old tests fail on the changed code), and untested (changed code no test reaches). Read next to the request; never a verdict (ADR 0023). Its first part was called the behavior inventory.

**Change report.** The one view of a verified change: advice (take, read, hold), the behavior delta, and every finding with its standing (problem, decide, risk, unverified, confirmed), source, reason, limits, and action (ADR 0023).

**Basis.** What a finding rests on: an executed command, static facts from git or the code, an observation only a person can make, or a model's opinion. Only executed and static findings confirm or refute.

**Verification level.** How much evidence verification gathers: fast (the tests that depend on the change; never a full confirmation), standard (the full suite and the behavior delta), deep (plus the model review). Chosen by the user, or deep for high-risk tasks and standard otherwise (ADR 0024).

**Lazy baseline.** A run checks the base commit only for checks that fail after the agent's turn, to learn whether they failed before (ADR 0024).

**Runner adapter.** A table entry in `runners.py` for one test runner: how to run single test files and how to read which tests failed.

**Rule-grounded review.** The model review that reads the full text of the business rules the spec cites, from the trusted repository, along with the spec and the diff, and must quote the rule a change breaks. Selective: it runs only for high-risk specs today (ADR 0022).

**Decoy.** A hand-written plausible wrong solution to a benchmark task (`evals/outcome/decoys/`). It must fail the grading; it shows what verification can and cannot catch.

**Replay.** Applying a recorded agent change to a fresh copy of its task and asking JAMNIK's verification for a verdict, without a model call (`evals.bench replay`). It counts correct changes JAMNIK would refuse.

**Model role.** What a model is chosen for: `compile` (spec), `implement` (the agent's turns), or `review` (the deep review). Each role resolves its choice from the task, the project, the global settings, then the default (ADR 0025).

**Agent guard.** What keeps an agent away from files named like secrets and from the home directory: enforced by the operating system (Codex), rules of the CLI (Claude Code), or none (ADR 0031).

**Requested and reported model.** Requested is what JAMNIK passed to the CLI; reported is what the CLI said it used. Interfaces show a model as used only when it was reported (ADR 0025).

**Tokens processed.** Every token a run's model calls read or wrote. Each call reads the conversation again, so it is not a context size (ADR 0030).

**Largest context.** The biggest input of one model call in a run. Reported by Claude Code, not by Codex.

**Run budget.** The number of processed tokens after which JAMNIK stops a run. JAMNIK's own, never a plan's limit.

**Call ledger.** The `calls` table: one row per model call JAMNIK started, with role, model, tokens, cost estimate, and time. The source of every usage number.

**Own usage.** Tokens of the calls JAMNIK makes for itself (compile, review), shown apart from the agent's turns (implement, fix).

**Forge.** The service that hosts a repository's pull requests. GitHub is the only one today, behind the `Forge` interface (ADR 0027).

**Readiness.** What stands between a pull request and its merge, as the forge reports it: conflicts, CI, reviews, open conversations. JAMNIK adds no opinion of its own.

**Pull evidence.** The taken runs whose files are part of a pull request's change, with their verdicts. Exact when the verified tree is the branch's tree (ADR 0027).
