import { expect, test } from "vitest";
import { choiceLabel, effortsFor, runModel, validModel } from "./models";
import type { Provider } from "./protocol";

const low = { id: "low", description: null };
const high = { id: "high", description: null };
const codex = {
  name: "codex",
  models: [
    { id: "gpt-x", name: "GPT X", efforts: [low], is_default: true },
    { id: "gpt-y", name: "GPT Y", efforts: [low, high], is_default: false },
  ],
  efforts: [low, high],
} as unknown as Provider;

test("a choice names what the CLI decides instead of guessing it", () => {
  expect(choiceLabel({ provider: "codex", model: null, effort: null }, [codex])).toBe("Codex · default model");
  expect(choiceLabel({ provider: "codex", model: "gpt-y", effort: "high" }, [codex])).toBe(
    "Codex · GPT Y · high",
  );
  expect(choiceLabel({ provider: "offline", model: null, effort: null })).toBe("Offline, no model");
});

test("efforts follow the model, and an unlisted model gets the provider's", () => {
  expect(effortsFor(codex, null)).toEqual([low]);
  expect(effortsFor(codex, "gpt-y")).toEqual([low, high]);
  expect(effortsFor(codex, "gpt-next")).toEqual([low, high]);
});

test("a requested model is never shown as confirmed", () => {
  const run = { agent: "codex", model: "gpt-x", effort: null, models: [] as string[] };
  expect(runModel(run)).toMatchObject({ name: "gpt-x", confirmed: false });
  expect(runModel({ ...run, models: ["gpt-y"] })).toMatchObject({ name: "gpt-y", confirmed: true });
});

test("a model name cannot be an option", () => {
  expect(validModel("claude-opus-5-5")).toBe(true);
  expect(validModel("opus[1m]")).toBe(true);
  expect(validModel("--model")).toBe(false);
});
