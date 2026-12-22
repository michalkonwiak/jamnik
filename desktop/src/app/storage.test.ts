import { beforeEach, expect, test, vi } from "vitest";
import { Drafts } from "./storage";

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
  });
});

test("text typed before the window closed is there in the next one", () => {
  new Drafts<string>("d").set("/shop", "half a thought");
  expect(new Drafts<string>("d").get("/shop")).toBe("half a thought");
});

test("text that was sent does not come back", () => {
  const first = new Drafts<string>("d").set("/shop", "sent");
  first.delete("/shop");
  expect(new Drafts<string>("d").size).toBe(0);
});

test("a store in another format is ignored, not fatal", () => {
  localStorage.setItem("d", "{broken");
  expect(new Drafts<string>("d").size).toBe(0);
});
