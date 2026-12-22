// How usage reads in the UI. Core did the counting; this is only presentation.
import type { Bucket, CallRole, LimitWindow, RunUsage, Totals } from "./protocol";

export type Range = "7" | "30" | "90" | "all";
export type Metric = "tokens" | "seconds" | "cost_usd";

export const ROLE_LABEL: Record<CallRole, string> = {
  compile: "Compile",
  answer: "Answers",
  implement: "Implement",
  fix: "Fix turns",
  review: "Review",
};

export interface Part {
  label: string;
  tokens: number;
  color: string;
  note?: string;
}

/** The parts of a total. They add up to it, so nothing is shown twice. */
export function spendParts(u: Pick<RunUsage, "fresh_input" | "cached_input" | "output" | "reasoning">): Part[] {
  const said = u.cached_input !== null;
  const parts: Part[] = [
    { label: said ? "New input" : "Input", tokens: u.fresh_input, color: "var(--series-agent)" },
    {
      label: "Read again from cache",
      tokens: u.cached_input ?? 0,
      color: "var(--line-strong)",
      note: "the conversation so far, on every call",
    },
    {
      label: "Output",
      tokens: u.output,
      color: "var(--series-own)",
      note: u.reasoning ? `${share(u.reasoning, u.output)} of it thinking` : undefined,
    },
  ];
  return parts.filter((p) => p.tokens > 0);
}

export const nearBudget = (spent: number, budget: number) => spent >= budget * 0.8;

/** Midnight at the start of the range, local time. Today counts as one of its days. */
export function since(range: Range, now: Date): number | null {
  if (range === "all") return null;
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() - Number(range) + 1);
  return day.getTime() / 1000;
}

export const defaultBucket = (range: Range): Bucket =>
  range === "all" ? "month" : range === "90" ? "week" : "day";

/** Change against the period before, as "+12%". Null when there is nothing to compare with. */
export function change(now: number | null, before: number | null | undefined): string | null {
  if (now === null || !before) return null;
  const percent = Math.round((now / before - 1) * 100);
  return percent === 0 ? "no change" : `${percent > 0 ? "+" : "−"}${Math.abs(percent)}%`;
}

/** Round axis values from 0 to at least `max`. */
export function ticks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const size = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * size).find((s) => s >= raw - 1e-12)!;
  return Array.from({ length: Math.ceil(max / step - 1e-9) + 1 }, (_, i) => i * step);
}

export function share(part: number, whole: number): string {
  if (!whole || !part) return "0%";
  const percent = (part / whole) * 100;
  return percent < 1 ? "<1%" : `${Math.round(percent)}%`;
}

export const formatCost = (usd: number): string =>
  usd > 0 && usd < 0.01 ? "<$0.01" : `$${usd.toFixed(2)}`;

/** The CLI's estimate, marked when some calls came without one. */
export function costText(t: Pick<Totals, "cost_usd" | "calls_without_cost">): string {
  if (t.cost_usd === null) return "Not reported";
  return `${t.calls_without_cost ? "≥ " : ""}${formatCost(t.cost_usd)}`;
}

export function windowLabel(w: LimitWindow): string {
  if (!w.minutes) return "Limit";
  if (w.minutes % 1440 === 0) {
    const days = w.minutes / 1440;
    return days === 7 ? "Weekly limit" : `${days}-day limit`;
  }
  return `${+(w.minutes / 60).toFixed(1)}-hour limit`;
}

export function resetText(at: number, now: number): string {
  const minutes = Math.max(0, Math.round((at - now) / 60));
  if (minutes < 60) return `resets in ${minutes} min`;
  if (minutes < 1440) return `resets in ${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  const when = new Date(at * 1000);
  return `resets ${when.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}`;
}
