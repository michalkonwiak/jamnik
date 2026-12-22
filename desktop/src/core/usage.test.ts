import { expect, test } from "vitest";
import { change, costText, resetText, share, since, ticks, windowLabel } from "./usage";

test("a range starts at midnight and includes today", () => {
  const start = since("7", new Date(2026, 11, 22, 15, 30))!;
  expect(new Date(start * 1000)).toEqual(new Date(2026, 11, 16));
  expect(since("all", new Date())).toBeNull();
});

test("a change needs something to compare with", () => {
  expect(change(120, 100)).toBe("+20%");
  expect(change(50, 100)).toBe("−50%");
  expect(change(50, 0)).toBeNull();
  expect(change(null, 5)).toBeNull();
});

test("axis values are round and cover the largest one", () => {
  expect(ticks(870)).toEqual([0, 250, 500, 750, 1000]);
  expect(ticks(100)).toEqual([0, 25, 50, 75, 100]);
  expect(ticks(0)).toEqual([0, 1]);
});

test("an unknown cost is never shown as zero", () => {
  expect(costText({ cost_usd: null, calls_without_cost: 3 })).toBe("Not reported");
  expect(costText({ cost_usd: 1.5, calls_without_cost: 1 })).toBe("≥ $1.50");
  expect(costText({ cost_usd: 0.004, calls_without_cost: 0 })).toBe("<$0.01");
});

test("small shares do not read as nothing", () => {
  expect(share(1, 1000)).toBe("<1%");
  expect(share(0, 1000)).toBe("0%");
});

test("limits are named by their window", () => {
  expect(windowLabel({ minutes: 300, used_percent: 1, resets_at: null })).toBe("5-hour limit");
  expect(windowLabel({ minutes: 10080, used_percent: 1, resets_at: null })).toBe("Weekly limit");
  expect(resetText(9000, 0)).toBe("resets in 2 h 30 min");
});
