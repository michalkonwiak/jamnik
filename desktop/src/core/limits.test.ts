import { expect, test } from "vitest";
import { codeText, named, notes, parseCost, parseTokens, tokensText } from "./limits";
import type { Hold, Tree } from "./protocol";

const tree = (t: Partial<Tree>): Tree => ({
  kind: "live",
  commit: "0123456789abcdef",
  ref: null,
  changed: [],
  left_out: [],
  packages: [],
  ignored: [],
  ...t,
});

test("the code a run works on names uncommitted work", () => {
  expect(codeText(tree({ changed: ["a.py"] }))).toBe("Your files as they are now, 1 uncommitted file included.");
  expect(codeText(tree({ kind: "snapshot", changed: ["a", "b"] }))).toContain("copy of your files as they are now, 2 un");
  expect(codeText(tree({ kind: "commit", ref: "main" }))).toBe(
    "A copy of main, at 01234567. Your own files are not part of it.",
  );
  expect(codeText(tree({ kind: "commit", ref: "0123456" }))).toContain("A copy of 01234567.");
  expect(codeText(tree({ kind: "commit" }))).toBe("A copy of your last commit, 01234567. You have no uncommitted files.");
  expect(codeText(tree({ commit: null }))).toBe("Your files as they are now.");
  expect(codeText(tree({ changed: ["a"] }), true)).toContain("as they were");
});

test("a long list of files is cut and counted", () => {
  expect(named(["a", "b", "c", "d", "e", "f"])).toBe("a, b, c, d and 2 more");
});

test("limits are read the way people write them", () => {
  expect(["800k", "1.2M", "1,5m", "250,000", "250 000", "90000"].map(parseTokens)).toEqual([
    800_000, 1_200_000, 1_500_000, 250_000, 250_000, 90_000,
  ]);
  expect(["", "lots", "-5", "0", "5x"].map(parseTokens)).toEqual(Array(5).fill(undefined));
  expect(["$2", "0,50", "x", "0"].map(parseCost)).toEqual([2, 0.5, undefined, undefined]);
  expect([800_000, 1_200_000, 1_250_000, 123_456].map(tokensText)).toEqual(["800k", "1.2M", "1250k", "123456"]);
});

test("only the limits that are set say what the CLI does at them", () => {
  const holds: Hold[] = [
    { limit: "tokens", stop: "between", says: "late" },
    { limit: "usd", stop: "never", says: "no cost" },
    { limit: "context", stop: "cli", says: "shortens" },
  ];
  expect(notes(holds, {})).toEqual(["late"]);
  expect(notes(holds, { max_context: 50_000 })).toEqual(["late", "shortens"]);
  expect(notes([{ limit: "tokens", stop: "inside", says: "stops" }], {})).toEqual([]);
});
