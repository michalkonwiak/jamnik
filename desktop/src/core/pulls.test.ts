import { expect, test } from "vitest";
import type { PullSummary, Thread } from "./protocol";
import { standing, threadTask } from "./pulls";

const open: PullSummary = {
  number: 7,
  title: "Cap discounts",
  author: "ada",
  head: "cap",
  base: "main",
  state: "open",
  draft: false,
  updated_at: "",
  review: null,
  failed: 0,
  pending: 0,
  passed: 0,
};

test("the worst news comes first", () => {
  expect(standing({ ...open, failed: 1, pending: 1, review: "approved" }).text).toBe("CI failed");
  expect(standing({ ...open, pending: 1, review: "approved" }).text).toBe("CI running");
  expect(standing({ ...open, passed: 3 }).text).toBe("CI passed");
  expect(standing({ ...open, state: "merged", failed: 1 }).text).toBe("merged");
});

test("a comment becomes a task as a quote with its place", () => {
  const thread: Thread = {
    path: "src/cart.py",
    line: 3,
    resolved: false,
    outdated: false,
    comments: [{ id: 1, author: "bo", body: "What about\nnegatives?", at: "" }],
  };
  expect(threadTask(open, thread)).toBe(
    "Address the review comment on src/cart.py:3 (pull request #7, Cap discounts).\n\nbo:\n> What about\n> negatives?",
  );
});
