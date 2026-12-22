import { describe, expect, it } from "vitest";
import type { RunView } from "./protocol";
import { actions, statusLabel, timeline, waits } from "./runs";

function run(over: Partial<RunView>): RunView {
  return {
    id: 1,
    repo: "/r",
    compile_id: 1,
    agent: "codex",
    model: null,
    effort: null,
    models: [],
    reviewer: null,
    user_tools: false,
    mode: "implement",
    exchanges: [],
    reply: null,
    steps: [],
    live: null,
    since: null,
    named: [],
    help: "spec",
    images: [],
    files: [],
    stood: null,
    spend: null,
    worktree: "/w",
    branch: "jamnik/run-1",
    base: "abc",
    limits: { max_rounds: 2, max_tokens: 1000, max_usd: null, max_context: null, basis: [], level: null },
    phase: "execute",
    status: "running",
    session: null,
    session_usage: null,
    rounds: 0,
    reviewed: false,
    tokens: 0,
    budgeted_tokens: 0,
    budgeted_usd: 0,
    cost_usd: 0,
    agent_seconds: 0,
    bundle: null,
    verified_tree: null,
    review: null,
    feedback: null,
    commit: null,
    message: null,
    note: null,
    evidence_ids: [],
    preexisting: [],
    baselined: [],
    closed: null,
    interrupted: false,
    failure: null,
    intent: null,
    report: null,
    protection: null,
    reads: null,
    tree: null,
    basis: null,
    stamps: {},
    stopped_by: null,
    actions: [],
    ...over,
  };
}

const states = (r: RunView) => timeline(r).map((s) => `${s.phase}:${s.state}`);

describe("timeline", () => {
  it("marks the current phase active and later ones pending", () => {
    expect(states(run({ phase: "verify" }))).toEqual([
      "execute:done",
      "verify:active",
      "fix:pending",
      "review:pending",
      "finish:pending",
    ]);
  });

  it("skips fix and review a finished run never needed", () => {
    expect(states(run({ phase: "done", status: "verified" }))).toEqual([
      "execute:done",
      "verify:done",
      "fix:skipped",
      "review:skipped",
      "finish:done",
    ]);
  });

  it("shows where an interrupted run stopped", () => {
    expect(states(run({ phase: "execute", interrupted: true }))[0]).toBe("execute:stopped");
  });
});

describe("actions", () => {
  it("lets the user take what checks refuted or never saw, and says which steps are left", () => {
    const base = { phase: "done", session: "s", files: ["a.py"] } satisfies Partial<RunView>;
    const bare = actions(run({ ...base, status: "changed" }));
    expect([bare.take, bare.check, bare.fix, bare.reply]).toEqual([true, true, false, true]);
    const refuted = actions(run({ ...base, status: "refuted", bundle: { changed_files: ["a.py"], checks: [{ verdict: "refuted" }] } as RunView["bundle"] }));
    expect([refuted.take, refuted.check, refuted.fix, refuted.reply]).toEqual([true, false, true, true]);
    const taken = actions(run({ ...base, status: "changed", closed: "taken" }));
    expect([taken.take, taken.reply, taken.goOn]).toEqual([false, false, true]);
  });

  it("offers resume and drop for an interrupted run, never cancel", () => {
    expect(actions(run({ phase: "execute", interrupted: true }))).toEqual({
      cancel: false,
      check: false,
      fix: false,
      goOn: false,
      resume: true,
      take: false,
      drop: true,
      reply: false,
      extend: false,
      tidy: false,
    });
  });

  it("offers drop but not take for a failed run", () => {
    const failed = run({ phase: "verify", status: "failed" });
    expect(actions(failed)).toMatchObject({ cancel: false, take: false, drop: true });
  });

  it("offers nothing on a closed run", () => {
    const closed = run({ phase: "done", status: "verified", closed: "taken" });
    expect(Object.values(actions(closed)).some(Boolean)).toBe(false);
    expect(statusLabel(closed)).toBe("Taken");
  });

  it("offers a follow-up on an answer and never a take or a drop", () => {
    const answered = run({ mode: "ask", branch: "", phase: "done", status: "answered", session: "s" });
    expect(actions(answered)).toMatchObject({ take: false, drop: false, reply: true });
    expect(waits(answered)).toBe(false);
  });

  it("offers no take when the change is empty", () => {
    const empty = run({ phase: "done", status: "no_change", bundle: null });
    expect(actions(empty).take).toBe(false);
    expect(waits(empty)).toBe(false);
  });

  it("offers more budget to a run its budget stopped", () => {
    expect(actions(run({ mode: "ask", status: "over_budget", session: "s" })).extend).toBe(true);
    expect(actions(run({ mode: "ask", status: "over_budget", session: null })).extend).toBe(false);
  });
});
