// How a run reads in the UI. Pure functions over Core's RunView: no rules Core owns are
// re-derived here, only presentation.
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
  return STEPS.map(({ phase, label }) => {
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

type Standing = Pick<RunView, "status" | "closed" | "interrupted">;

export function statusTone(run: Standing): Tone {
  if (run.interrupted) return "inconclusive";
  const tones: Record<Status, Tone> = {
    running: "running",
    verified: "confirmed",
    refuted: "refuted",
    inconclusive: "inconclusive",
    over_budget: "refuted",
    failed: "refuted",
  };
  return tones[run.status];
}

export function statusLabel(run: Standing): string {
  if (run.closed) return run.closed === "taken" ? "Taken" : "Dropped";
  if (run.interrupted) return "Interrupted";
  const labels: Record<Status, string> = {
    running: "Running",
    verified: "Verified",
    refuted: "Refuted",
    inconclusive: "Inconclusive",
    over_budget: "Over budget",
    failed: "Failed",
  };
  return labels[run.status];
}

/** What the user can do with the run now. Core still refuses anything that is not allowed. */
export function actions(run: RunView) {
  const open = run.closed === null;
  return {
    cancel: open && run.status === "running" && !run.interrupted,
    resume: open && run.interrupted,
    take: open && run.phase === "done",
    drop: open && (run.status !== "running" || run.interrupted),
  };
}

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
