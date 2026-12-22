import { expect, it } from "vitest";
import { defaults, parsePreferences } from "./preferences";

it("recovers from damaged or unsupported settings", () => {
  for (const value of [
    null,
    "{",
    "null",
    "42",
    '{"agent":"x","rounds":-1,"review":"false","text":3,"wrap":0}',
  ]) {
    expect(parsePreferences(value)).toEqual(defaults);
  }
});
it("restores supported options independently, including zero automatic fixes", () => {
  const saved = { agent: "codex", review: false, rounds: 0, text: "large", wrap: false, reducedMotion: true };
  expect(parsePreferences(JSON.stringify(saved))).toEqual(saved);
  expect(parsePreferences('{"agent":"claude","rounds":6}')).toEqual({ ...defaults, agent: "claude" });
});
