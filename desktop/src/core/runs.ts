// How a run reads in the UI. Pure functions over Core's RunView: no rules Core owns are
// re-derived here, only presentation.
import { answers, edits } from "./modes";
import type { Phase, RunView, Status } from "./protocol";

export type StepState = "done" | "active" | "pending" | "skipped" | "stopped";

export interface Step {
  phase: Phase;
  label: string;
  state: StepState;
}

const STEPS: { phase: Phase; label: string }[] = [
  { phase: "execute", label: "Agent" },
  { phase: "verify", label: "Verify" },
  { phase: "fix", label: "Fix" },
  { phase: "review", label: "Review" },
  { phase: "finish", label: "Finish" },
];

// "baseline" is only in runs checkpointed before the baseline became lazy (ADR 0024).
const ORDER: Phase[] = ["baseline", "execute", "verify", "fix", "review", "finish", "done"];

/** The run's phases as a timeline. Fix and review are skipped when the run never needed them. */
export function timeline(run: RunView): Step[] {
  const at = ORDER.indexOf(run.phase);
  const halted = run.interrupted || (run.status !== "running" && run.phase !== "done");
  // Only a specification comes with fix rounds and a review.
  const steps = run.help === "spec" ? STEPS : STEPS.filter((s) => s.phase !== "fix" && s.phase !== "review");
  return steps.map(({ phase, label }) => {
    const i = ORDER.indexOf(phase);
    let state: StepState;
    if (i < at) state = "done";
    else if (i === at) state = halted ? "stopped" : "active";
    else state = "pending";
    if (phase === "fix" && state === "done" && run.rounds === 0) state = "skipped";
    if (phase === "review" && state === "done" && !run.reviewed) state = "skipped";
    if (run.phase === "done" && state === "pending") state = "skipped";
    return { phase, label, state };
  });
}

export type Tone = "confirmed" | "refuted" | "inconclusive" | "running" | "neutral";

type Standing = Pick<RunView, "mode" | "status" | "closed" | "interrupted">;

export function statusTone(run: Standing): Tone {
  if (run.interrupted) return "inconclusive";
  const tones: Record<Status, Tone> = {
    running: "running",
    answered: "neutral",
    changed: "neutral",
    no_change: "neutral",
    verified: "confirmed",
    refuted: "refuted",
    inconclusive: "inconclusive",
    over_budget: "inconclusive",
    failed: "refuted",
  };
  return tones[run.status];
}

export function statusLabel(run: Standing): string {
  if (run.closed && run.closed !== "empty" && !answers(run.mode)) return run.closed === "taken" ? "Taken" : "Dropped";
  if (run.interrupted) return "Interrupted";
  const checks = run.mode === "verify";
  const labels: Record<Status, string> = {
    running: "Running",
    answered: "Answered",
    changed: "Changed, not checked",
    no_change: "No changes",
    verified: checks ? "Checks pass" : "Verified",
    refuted: checks ? "Checks fail" : "Refuted",
    inconclusive: "Inconclusive",
    over_budget: "Stopped at a limit",
    failed: "Failed",
  };
  return labels[run.status];
}

/** What the user can do with the run now. Core still refuses anything that is not allowed. */
export function actions(run: RunView) {
  const open = run.closed === null;
  const ended = run.status !== "running";
  const isolated = edits(run.mode);
  const settled = open && ended && run.phase === "done";
  return {
    cancel: open && run.status === "running" && !run.interrupted,
    resume: open && run.interrupted,
    // Only a change can be taken, so a run without one never offers it.
    take: settled && isolated && !!(run.files.length || run.bundle?.changed_files.length),
    drop: open && isolated && (ended || run.interrupted),
    /** The copy an answer was read from, when it was not about the user's own files. */
    tidy: open && !isolated && ended && run.worktree !== run.repo,
    /** Another message to the same session. */
    reply: ended && open && !!run.session && (answers(run.mode) || (isolated && run.phase === "done")),
    /** A new run that goes on from this conversation: its own copy is gone. */
    goOn: !open && ended && isolated && !!run.session,
    /** The checks, on a change that nothing checked. */
    check: settled && isolated && !run.bundle && run.files.length > 0,
    /** Another agent turn, with what the checks refuted. */
    fix: settled && isolated && !!run.session && !!run.bundle?.checks.some((c) => c.verdict === "refuted"),
    /** More room for a run its own budget stopped. */
    extend: open && !!run.session && run.status === "over_budget",
  };
}

/** Whether the user still has something to do with it. An answer waits for nothing. */
export const waits = (run: Standing) =>
  !run.closed && (run.interrupted || (run.status !== "running" && edits(run.mode) && run.status !== "no_change"));

export function formatTokens(n: number): string {
  if (n < 1000) return String(n);
  if (n < 100_000) return `${(n / 1000).toFixed(1)}k`;
  if (n < 1_000_000) return `${Math.round(n / 1000)}k`;
  return `${(n / 1_000_000).toFixed(n < 10_000_000 ? 2 : 1)}M`;
}

export function formatSeconds(s: number): string {
  const all = Math.round(s);
  const m = Math.floor(all / 60);
  if (all < 60) return `${all}s`;
  return m < 60 ? `${m}m ${all % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
}
