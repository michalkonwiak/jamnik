import { describe, expect, it } from "vitest";
import type { RunView } from "./protocol";
import { actions, installedAgents, statusLabel, timeline } from "./runs";

function run(over: Partial<RunView>): RunView {
  return {
    id: 1,
    repo: "/r",
    compile_id: 1,
    agent: "codex",
    model: null,
    user_tools: false,
    worktree: "/w",
    branch: "jamnik/run-1",
    base: "abc",
    limits: { max_rounds: 2, max_tokens: 1000, max_usd: null },
    phase: "baseline",
    status: "running",
    session: null,
    rounds: 0,
    reviewed: false,
    tokens: 0,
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
    closed: null,
    interrupted: false,
    failure: null,
    intent: null,
    report: null,
    ...over,
  };
}

const states = (r: RunView) => timeline(r).map((s) => `${s.phase}:${s.state}`);

describe("timeline", () => {
  it("marks the current phase active and later ones pending", () => {
    expect(states(run({ phase: "verify" }))).toEqual([
      "baseline:done",
      "execute:done",
      "verify:active",
      "fix:pending",
      "review:pending",
      "finish:pending",
    ]);
  });

  it("skips fix and review a finished run never needed", () => {
    expect(states(run({ phase: "done", status: "verified" }))).toEqual([
      "baseline:done",
      "execute:done",
      "verify:done",
      "fix:skipped",
      "review:skipped",
      "finish:done",
    ]);
  });

  it("shows where an interrupted run stopped", () => {
    expect(states(run({ phase: "execute", interrupted: true }))[1]).toBe("execute:stopped");
  });
});

describe("actions", () => {
  it("offers resume and drop for an interrupted run, never cancel", () => {
    expect(actions(run({ phase: "execute", interrupted: true }))).toEqual({
      cancel: false,
      resume: true,
      take: false,
      drop: true,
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
});

it("lists only agents doctor found on PATH", () => {
  const findings = [
    { name: "claude CLI", level: "ok" as const, detail: "2.1", fix: "" },
    { name: "codex CLI", level: "warn" as const, detail: "not on PATH", fix: "" },
  ];
  expect(installedAgents(findings)).toEqual(["claude"]);
});
