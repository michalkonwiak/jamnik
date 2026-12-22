import { isLevel, type Level } from "../core/help";
import { readLocal, saveLocal } from "./storage";
import { createContext, useContext, useState } from "react";
import { useReducedMotion } from "motion/react";

export const defaults = {
  review: true,
  rounds: 2,
  text: "standard" as "standard" | "large",
  reducedMotion: false,
  wrap: true,
  attention: true,
  /** Which editor opens files; null: the first one Core finds. */
  editor: null as string | null,
  /** How much JAMNIK does with a request; the last choice made in the composer. */
  level: "enhance" as Level,
  /** Projects whose runs get the user's own MCP servers and CLI settings, by root. */
  ownTools: [] as string[],
};
export type Preferences = typeof defaults;
const key = "jamnik.preferences.v1";

export function parsePreferences(raw: string | null): Preferences {
  if (!raw) return defaults;
  try {
    const value = JSON.parse(raw);
    if (!value || typeof value !== "object") return defaults;
    return {
      review: typeof value.review === "boolean" ? value.review : defaults.review,
      rounds:
        Number.isInteger(value.rounds) && value.rounds >= 0 && value.rounds <= 5
          ? value.rounds
          : defaults.rounds,
      text: value.text === "large" ? "large" : "standard",
      reducedMotion: value.reducedMotion === true,
      wrap: value.wrap !== false,
      attention: value.attention !== false,
      editor: typeof value.editor === "string" ? value.editor : null,
      ownTools: Array.isArray(value.ownTools)
        ? value.ownTools.filter((root: unknown) => typeof root === "string")
        : defaults.ownTools,
      level: isLevel(value.level) ? value.level : defaults.level,
    };
  } catch {
    return defaults;
  }
}

export const PreferencesContext = createContext(defaults);
export const UpdatePreferences = createContext<(patch: Partial<Preferences>) => void>(() => {});
export function useMotionPreference() {
  const system = useReducedMotion();
  return useContext(PreferencesContext).reducedMotion || system === true;
}

export function usePreferences() {
  const [values, setValues] = useState(() => parsePreferences(readLocal(key)));
  const [error, setError] = useState(false);
  function update(patch: Partial<Preferences>) {
    const next = { ...values, ...patch };
    setValues(next);
    setError(!saveLocal(key, JSON.stringify(next)));
  }
  return { values, update, error };
}
