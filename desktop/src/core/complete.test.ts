import { expect, test } from "vitest";
import { askedAt, completed } from "./complete";
import { asked, gated } from "./help";

test.each([
  ["look at @car", { kind: "file", query: "car", from: 8 }],
  ["@", { kind: "file", query: "", from: 0 }],
  ["use $rel", { kind: "skill", query: "rel", from: 4 }],
  ["mail me@example", null],
  ["costs $5", null],
  ["echo $HOME", null],
  ["@cart.py then", null],
])("%j", (text, found) => {
  expect(askedAt(text, text.length)).toEqual(found);
});

test("the word at the caret is replaced and the rest stays", () => {
  const text = "fix @ca in tests";
  expect(completed(text, 7, askedAt(text, 7)!, "src/cart.py")).toEqual({ text: "fix src/cart.py in tests", caret: 15 });
  expect(completed("@ca", 3, askedAt("@ca", 3)!, "src/cart.py")).toEqual({ text: "src/cart.py ", caret: 12 });
});

test("autopilot changes only what a change does", () => {
  expect(asked("autopilot", null, "implement")).toEqual({ help: "spec", mode: "autopilot" });
  expect(asked("autopilot", null, "ask")).toEqual({ help: "spec", mode: null });
  expect(asked("direct", "plan", "ask")).toEqual({ help: "direct", mode: "plan" });
  expect([gated("spec", "implement"), gated("spec", "ask"), gated("enhance", "implement")]).toEqual([true, false, false]);
});
