// How the checkout reads in the UI. Core decides what git reports and what is allowed.
import type { ChangedFile, GitStatus } from "./protocol";

export interface Groups {
  conflicts: ChangedFile[];
  staged: ChangedFile[];
  unstaged: ChangedFile[];
}

/** A file with staged and unstaged parts appears in both lists. */
export function groups(files: ChangedFile[]): Groups {
  return {
    conflicts: files.filter((f) => f.conflict),
    staged: files.filter((f) => f.staged !== null),
    unstaged: files.filter((f) => f.unstaged !== null && !f.conflict),
  };
}

export const counted = (n: number, one: string, many = `${one}s`) =>
  `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** Where the branch stands against its remote branch, in words. */
export function tracking(s: GitStatus): string {
  if (!s.head) return "no commits yet";
  if (!s.push) return s.branch ? "no remote" : "detached HEAD";
  if (!s.upstream) return "not on the remote yet";
  if (!s.ahead && !s.behind) return `up to date with ${s.upstream}`;
  return [s.ahead && `${s.ahead} ahead`, s.behind && `${s.behind} behind`]
    .filter(Boolean)
    .join(", ")
    .concat(` ${s.upstream}`);
}

export function ago(at: number, now: number): string {
  const minutes = Math.max(0, Math.floor((now - at) / 60));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h ago`;
  if (minutes < 1440 * 14) return counted(Math.floor(minutes / 1440), "day").concat(" ago");
  return new Date(at * 1000).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
}
