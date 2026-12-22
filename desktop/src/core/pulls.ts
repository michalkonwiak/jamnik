// How pull requests read in the UI, and the tasks they turn into.
import type { Pull, PullSummary, ReadyItem, Thread } from "./protocol";
import type { Tone } from "./runs";

export const READY_TONE: Record<ReadyItem["state"], Tone> = {
  ok: "confirmed",
  waiting: "running",
  blocked: "refuted",
  note: "neutral",
};

/** CI and review in a few words, worst news first. */
export function standing(p: PullSummary): { tone: Tone; text: string } {
  if (p.state !== "open") return { tone: "neutral", text: p.state };
  if (p.failed) return { tone: "refuted", text: "CI failed" };
  if (p.review === "changes_requested") return { tone: "refuted", text: "changes requested" };
  if (p.pending) return { tone: "running", text: "CI running" };
  if (p.draft) return { tone: "neutral", text: "draft" };
  if (p.review === "approved") return { tone: "confirmed", text: "approved" };
  if (p.review === "required") return { tone: "running", text: "needs review" };
  return p.passed ? { tone: "confirmed", text: "CI passed" } : { tone: "neutral", text: "open" };
}

const quoted = (text: string) =>
  text
    .trim()
    .split("\n")
    .map((line) => `> ${line}`)
    .join("\n");

/** A task for the agent. The comment is someone else's text, so it stays a quote the user edits. */
export function threadTask(pull: Pick<Pull, "number" | "title">, thread: Thread): string {
  const place = thread.line ? `${thread.path}:${thread.line}` : thread.path;
  const said = thread.comments.map((c) => `${c.author}:\n${quoted(c.body)}`).join("\n\n");
  return `Address the review comment on ${place} (pull request #${pull.number}, ${pull.title}).\n\n${said}`;
}

export function checkTask(pull: Pick<Pull, "number" | "title">, check: string): string {
  return `The CI check "${check}" fails on pull request #${pull.number}, ${pull.title}. Reproduce the failure with this repository's checks and fix its cause.`;
}
