// How the modes read in the UI. Core decides which one a request gets and what it does.
import type { Mode } from "./protocol";

export interface ModeInfo {
  mode: Mode;
  label: string;
  /** What it does, for choosing between them. */
  does: string;
  /** The button that starts it. */
  start: string;
}

export const MODES: ModeInfo[] = [
  { mode: "ask", label: "Ask", does: "Answers a question. Changes nothing.", start: "Ask" },
  {
    mode: "investigate",
    label: "Investigate",
    does: "Finds out how or why, with evidence from the code. Changes nothing.",
    start: "Investigate",
  },
  { mode: "plan", label: "Plan", does: "Writes the steps to a change. Changes nothing.", start: "Write the plan" },
  { mode: "review", label: "Review", does: "Assesses code or your current changes. Changes nothing.", start: "Review" },
  {
    mode: "implement",
    label: "Implement",
    does: "Changes files in a separate copy, then runs your checks.",
    start: "Compile",
  },
  { mode: "verify", label: "Verify", does: "Runs your checks on the files as they are. Uses no model.", start: "Run checks" },
  {
    mode: "autopilot",
    label: "Autopilot",
    does: "Implements with a model review and more fix rounds. Uses the most tokens.",
    start: "Compile",
  },
];

export const modeInfo = (mode: Mode): ModeInfo => MODES.find((m) => m.mode === mode)!;

/** The result is the agent's reply: no copy of the project, no plan to approve, nothing to take. */
export const answers = (mode: Mode) =>
  mode === "ask" || mode === "investigate" || mode === "plan" || mode === "review";

/** Has a plan to look over before it starts. */
export const edits = (mode: Mode) => mode === "implement" || mode === "autopilot";

/** The request that carries an answer over into a change. */
export function followUp(mode: Mode, question: string, answer: string): string {
  return mode === "plan"
    ? `Carry out this plan.\n\n${answer}`
    : `Make the changes this answer recommends.\n\nI asked: ${question}\n\nThe answer:\n\n${answer}`;
}
