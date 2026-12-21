# Research behind JAMNIK

This document records what the design rests on: what the literature and the strongest existing tools show, where they fall short, and which JAMNIK decision each finding drove. A claim without a source here is labeled as our inference.

## Findings that shape the design

### Long context degrades, so context is selected, not dumped

- Liu et al., "Lost in the Middle: How Language Models Use Long Contexts" (TACL 2024, [arXiv:2307.03172](https://arxiv.org/abs/2307.03172)). Accuracy is highest when the relevant passage sits at the start or end of the input and drops when it sits in the middle.
- Hong, Troynikov, and Huber, "Context Rot" (Chroma, July 2025, [report](https://research.trychroma.com/context-rot)). Across 18 models, reliability falls as input length grows, even on simple tasks, and distractors make it worse. Needle-in-a-haystack scores hide this.
- Modarressi et al., "NoLiMa" ([arXiv:2502.05167](https://arxiv.org/abs/2502.05167)). Performance drops sharply with length once the match between question and answer is not lexical.

Decisions. The renderer puts the request and requirements first and the Definition of Done last, with context between them (`render.py`). Context is file paths with symbol outlines, not file contents. The agent reads what it needs. Every target has a token budget, and context is trimmed first.

### Simple, deterministic pipelines beat elaborate agents more often than expected

- Anthropic, "Building effective agents" (December 2024). Recommends the simplest workflow that works and composable patterns over frameworks.
- Xia et al., "Agentless" ([arXiv:2407.01489](https://arxiv.org/abs/2407.01489)). A fixed localize, repair, and validate pipeline was competitive with agent systems on SWE-bench Lite at lower cost.

Decision. Process (workflow steps, risk, Definition of Done) comes from lookup tables in `policy.py`. The model does not choose the process, so the same request gets the same process every time.

### More agents cost more, and help only on some task shapes

- Anthropic, "How we built our multi-agent research system" (June 2025). Multi-agent runs used about 15 times the tokens of a chat. Token usage explained most of the performance variance on their browsing eval. They note that coding tasks parallelize less well than research.
- Cognition, "Don't Build Multi-Agents" (June 2025). Subagents that do not share full context make conflicting decisions.

Decision. JAMNIK makes one model call per compile. Multi-agent orchestration is on the roadmap (M5) behind a measurement gate. It ships only for task shapes where the benchmark shows a gain.

### Instructions can be compiled and optimized like programs

- Khattab et al., "DSPy" ([arXiv:2310.03714](https://arxiv.org/abs/2310.03714)). Declares LM calls as typed signatures and compiles prompts against a metric.

Decision. The compiler emits a typed IR (`TaskSpec`), and the model fills a strict JSON schema (`Draft`). Prompt changes are judged by `evals/compiler_eval.py`, not by reading the output and liking it. We did not adopt DSPy's automatic optimizers yet. With 12 eval cases, an optimizer would overfit.

### Perceived productivity is not measured productivity

- METR, "Measuring the Impact of Early-2025 AI on Experienced Open-Source Developer Productivity" (July 2025). Experienced developers were 19% slower with AI tools while believing they were about 20% faster.

Decision. JAMNIK makes no claim about outcomes until milestone M1 measures them with hidden tests. The README reports only the compiler metrics measured so far.

### Prompt injection is a property of the system, not the prompt

- Willison, "The lethal trifecta for AI agents" (June 2025). Private data, untrusted content, and a way to send data out, together, make an agent exploitable.
- Debenedetti et al., "CaMeL" ([arXiv:2503.18813](https://arxiv.org/abs/2503.18813)). Defends by separating control flow from untrusted data instead of asking the model to resist.

Decision. The compile call runs with every tool disabled (`--tools ""` for Claude, a read-only sandbox for Codex). Repository text can then shape the spec but cannot run commands or send data anywhere. Secret-looking files are never read. See [SECURITY.md](../SECURITY.md).

### Agents need a cheap map of the repository

- Aider's repository map ([docs](https://aider.chat/docs/repomap.html)) ranks files and symbols and sends a compact outline instead of whole files.

Decision. `repo.py` ranks files against the request with BM25 over identifier-split path and symbol tokens, then sends outlines of the best matches and bare paths for the rest. Tree-sitter parsing and graph ranking are deferred to M4, when an eval shows lexical ranking failing. Update 2026-12-21: `evals/context_eval.py` scores offline file selection against the outcome benchmark's reference solutions. Polish requests missed English code (recall 0.567 over 25 tasks); a Polish-to-English glossary and exact-identifier matching raised it to 0.88 (`evals/results/context-offline-20261221-{before,after}.json`). The remaining misses need meaning, not words ("dłuższe wynajmy powinny być tańsze" for `pricing.py`).

## Prior work: skill-based agent workflows

pstack (Lauren Tan) is a set of Markdown skills for coding agents: short principles, playbooks, and workflow skills such as `/interrogate`, `/arena`, and `/swarm`. Sources: the published skills and Flavio Copes, ["A deep dive into pstack"](https://flaviocopes.com/pstack/).

Ideas JAMNIK shares with it:

- Verification against the real artifact before calling work done.
- Short principles with clear triggers instead of one long system prompt.
- Isolated worktrees for parallel writers.
- Human approval for changes to the agent's own rules.

Where JAMNIK takes a different design path:

- Rules live in code where they can. Grounding is a check in `compiler.ground`, not an instruction to the model.
- The request becomes a typed `TaskSpec` with an origin on every requirement before any agent sees it.
- Kind, risk, and workflow come from `policy.py` tables, so the same input gets the same process.
- Evaluations ship with the code and their results are committed as JSON.

The two approaches compose: a JAMNIK spec can be the input to a skill-driven session. The outcome benchmark includes that skill set alone and combined with JAMNIK as reference conditions, alongside the raw prompt.

## Open questions this research does not settle

- Does a compiled spec raise first-pass success on real tasks, or only make the prompt look better? M1 answers this.
- Do blocking questions save more time than they cost? M1 counts user interventions in both arms.
- At what repository size does lexical ranking stop finding the right files? Unknown. M4 adds a larger fixture to find out.
