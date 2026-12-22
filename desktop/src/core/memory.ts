// How project memory reads in the UI. Core decides what is used and what is stale.
import type { Event as MemoryEvent, MemoryView } from "./protocol";

export interface MemoryGroups {
  /** Suggested, not used until the user confirms them. */
  waiting: MemoryView[];
  /** Confirmed, but the repository moved on, so Core stopped using them. */
  stale: MemoryView[];
  used: MemoryView[];
}

export function memoryGroups(all: MemoryView[]): MemoryGroups {
  const confirmed = all.filter((m) => m.status === "confirmed");
  return {
    waiting: all.filter((m) => m.status === "candidate"),
    stale: confirmed.filter((m) => m.stale !== null),
    used: confirmed.filter((m) => m.stale === null),
  };
}

const ACTIONS: Record<string, string> = {
  add: "Added",
  suggest: "Suggested by an agent",
  propose: "Noted from your answer",
  confirmed: "Confirmed",
  rejected: "Rejected",
  forgotten: "Forgotten",
  repin: "Kept as still true",
};

export function actionLabel(action: string): string {
  if (action.startsWith("promote")) return "Confirmed by the same answer again";
  if (action.startsWith("revert")) return "Undone";
  return ACTIONS[action] ?? action;
}

/** Undo is offered for the last change to each fact. An earlier one would also undo what came
 * after it, and a suggestion has its own Reject. */
export function undoable(events: MemoryEvent[]): Set<number> {
  const seen = new Set<number>();
  const out = new Set<number>();
  for (const e of [...events].sort((a, b) => b.id - a.id)) {
    if (seen.has(e.memory_id)) continue;
    seen.add(e.memory_id);
    if (e.action !== "suggest" && e.action !== "propose") out.add(e.id);
  }
  return out;
}
