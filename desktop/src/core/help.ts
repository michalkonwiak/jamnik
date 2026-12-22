// How much JAMNIK does with a request (ADR 0037). Autopilot is Core's mode of that name; in the UI
// it is the last step of the same scale.
import { edits } from "./modes";
import type { Help, Mode } from "./protocol";

export type Level = Help | "autopilot";

export const LEVELS: { level: Level; label: string; does: string }[] = [
  { level: "direct", label: "Direct", does: "Sends your words as they are. Checks run when you ask for them." },
  {
    level: "enhance",
    label: "Enhance",
    does: "Adds where to look and the project's rules, worked out on this computer. Your checks run after a change.",
  },
  {
    level: "spec",
    label: "Spec",
    does: "Writes a specification for you to approve before a change, and checks the result against it.",
  },
  {
    level: "autopilot",
    label: "Autopilot",
    does: "Spec, then fixes what checks refute and has the change reviewed by a model. Uses the most tokens.",
  },
];

export const isLevel = (value: unknown): value is Level => LEVELS.some((l) => l.level === value);

/** Whether a plan is shown for approval before anything starts. Only a change has one. */
export const gated = (level: Level, mode: Mode) => edits(mode) && (level === "spec" || level === "autopilot");

/** What Core is asked for: its help level, and the mode, which autopilot changes for a change. */
export function asked(level: Level, picked: Mode | null, read: Mode | null): { help: Help; mode: Mode | null } {
  if (level !== "autopilot") return { help: level, mode: picked };
  const mode = picked ?? read;
  return { help: "spec", mode: mode && edits(mode) ? "autopilot" : picked };
}
