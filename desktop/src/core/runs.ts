// How a run reads in the UI. Pure functions over Core's RunView: no rules Core owns are
// re-derived here, only presentation.
import type { DoctorFinding, Phase, RunView, Status } from "./protocol";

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

export function statusTone(run: RunView): Tone {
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

export function statusLabel(run: RunView): string {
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

export type AgentName = "claude" | "codex";

/** Agent CLIs that `jamnik doctor` found on PATH. Being installed does not mean signed in. */
export function installedAgents(findings: DoctorFinding[]): AgentName[] {
  return (["claude", "codex"] as const).filter((agent) =>
    findings.some((f) => f.name === `${agent} CLI` && f.level === "ok"),
  );
}

export function formatTokens(n: number): string {
  if (n < 1000) return String(n);
  if (n < 100_000) return `${(n / 1000).toFixed(1)}k`;
  return `${Math.round(n / 1000)}k`;
}

export function formatSeconds(s: number): string {
  if (s < 60) return `${Math.round(s)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.round(s - m * 60)}s`;
}
