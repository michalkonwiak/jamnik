// What a run works on and may spend, in words. Core decides both; this only says it.
import type { Budget, CapsInput, Hold, Tree } from "./protocol";
import { formatTokens } from "./runs";

const count = (n: number) => `${n} uncommitted file${n === 1 ? "" : "s"}`;

/** Which version of the code a run works on, or worked on. */
export function codeText(tree: Tree, past = false): string {
  const n = tree.changed.length;
  const at = tree.commit?.slice(0, 8) ?? "";
  const now = past ? "as they were" : "as they are now";
  switch (tree.kind) {
    case "commit": {
      if (!tree.ref) return `A copy of your last commit, ${at}.${tree.left_out.length ? "" : ` You ${past ? "had" : "have"} no uncommitted files.`}`;
      const named = !tree.commit?.startsWith(tree.ref) ? `${tree.ref}, at ${at}` : at;
      return `A copy of ${named}. Your own files ${past ? "were" : "are"} not part of it.`;
    }
    case "snapshot":
      return `A copy of your files ${now}, ${count(n)} included.`;
    case "live":
      return n ? `Your files ${now}, ${count(n)} included.` : `Your files ${now}${at ? `, at ${at}` : ""}.`;
  }
}

/** The first few names, and how many more. */
export const named = (paths: string[], shown = 4) =>
  paths.slice(0, shown).join(", ") + (paths.length > shown ? ` and ${paths.length - shown} more` : "");

/** "800k", "1.2M", "250,000" → a number of tokens; undefined when it is not one. */
export function parseTokens(text: string): number | undefined {
  const m = /^\s*(\d+(?:[.,]\d+)?|\d{1,3}(?:[ ,]\d{3})+)\s*([km]?)\s*$/i.exec(text);
  if (!m) return undefined;
  const unit = m[2]!.toLowerCase();
  const plain = m[1]!;
  const value = unit
    ? Number(plain.replace(",", ".")) * (unit === "k" ? 1e3 : 1e6)
    : Number(plain.replace(/[ ,]/g, ""));
  return Number.isFinite(value) && value >= 1 ? Math.round(value) : undefined;
}

export function parseCost(text: string): number | undefined {
  const m = /^\s*\$?\s*(\d+(?:[.,]\d+)?)\s*$/.exec(text);
  const value = m ? Number(m[1]!.replace(",", ".")) : 0;
  return value > 0 ? value : undefined;
}

/** A limit as the user would type it. */
export const tokensText = (n: number) =>
  n % 100_000 === 0 && n >= 1_000_000 ? `${n / 1e6}M` : n % 1000 === 0 ? `${n / 1000}k` : String(n);

/** What the agent CLI does at each limit that is set, where that is not simply stopping there. */
export function notes(holds: Hold[], limits: CapsInput): string[] {
  const set: Record<Hold["limit"], boolean> = {
    tokens: true,
    usd: limits.max_usd != null,
    context: limits.max_context != null,
  };
  return holds.filter((h) => set[h.limit] && h.stop !== "inside").map((h) => h.says);
}

/** The figure in one line: chosen, from the record, or an estimate. */
export function proposal(budget: Budget): string {
  const from = budget.runs ? `from ${budget.runs} earlier runs` : "an estimate";
  return `${formatTokens(budget.tokens)} proposed, ${from}`;
}
