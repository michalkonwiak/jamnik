import { expect, test } from "vitest";
import { ago, groups, tracking } from "./git";
import type { ChangedFile, GitStatus } from "./protocol";

const file = (over: Partial<ChangedFile>): ChangedFile => ({
  path: "a",
  old_path: null,
  staged: null,
  unstaged: null,
  untracked: false,
  conflict: false,
  secret: false,
  ...over,
});

test("a partly staged file is in both lists, a conflict only in its own", () => {
  const both = file({ staged: "modified", unstaged: "modified" });
  const clash = file({ path: "b", unstaged: "modified", conflict: true });
  expect(groups([both, clash])).toEqual({ conflicts: [clash], staged: [both], unstaged: [both] });
});

test("tracking names the state before the first push and after it", () => {
  const push = { remote: "origin", branch: "x", url: "", exists: false, commits: 1 };
  const base = { head: "a", branch: "x", push, upstream: null, ahead: 0, behind: 0 } as unknown as GitStatus;
  expect(tracking(base)).toBe("not on the remote yet");
  expect(tracking({ ...base, upstream: "origin/x" })).toBe("up to date with origin/x");
  expect(tracking({ ...base, upstream: "origin/x", ahead: 2, behind: 1 })).toBe("2 ahead, 1 behind origin/x");
  expect(tracking({ ...base, push: null })).toBe("no remote");
});

test("times read as distances, then as dates", () => {
  expect(ago(0, 30)).toBe("just now");
  expect(ago(0, 7200)).toBe("2 h ago");
  expect(ago(0, 86400)).toBe("1 day ago");
});
