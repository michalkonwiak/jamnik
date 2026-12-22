import { expect, test } from "vitest";
import { actionLabel, memoryGroups, undoable } from "./memory";
import type { Event as MemoryEvent, MemoryView } from "./protocol";

const fact = (id: number, patch: Partial<MemoryView> = {}): MemoryView => ({
  id,
  scope: "/shop",
  claim: "Discounts are percentages.",
  origin: "stated by the user",
  source: null,
  pin: null,
  status: "confirmed",
  seen: 1,
  at: 0,
  refs: [],
  stale: null,
  ...patch,
});
const event = (id: number, memory_id: number, action: string): MemoryEvent => ({
  id,
  at: 0,
  memory_id,
  action,
  before: null,
  after: fact(memory_id),
});

test("a stale fact is not listed among the used ones", () => {
  const g = memoryGroups([fact(1), fact(2, { stale: "cart.py changed" }), fact(3, { status: "candidate" })]);
  expect([g.used, g.stale, g.waiting].map((l) => l.map((m) => m.id))).toEqual([[1], [2], [3]]);
});

test("only the last change to a fact can be undone, and a suggestion cannot", () => {
  const events = [event(4, 1, "forgotten"), event(3, 2, "propose"), event(1, 1, "add")];
  expect([...undoable(events)]).toEqual([4]);
});

test("actions read as words", () => {
  expect(actionLabel("promote: the same answer recurred")).toBe("Confirmed by the same answer again");
  expect(actionLabel("revert #12")).toBe("Undone");
});
