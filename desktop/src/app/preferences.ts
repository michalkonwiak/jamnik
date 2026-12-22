import { readLocal, saveLocal } from "./storage";
import { createContext, useContext, useState } from "react";
import { useReducedMotion } from "motion/react";
import type { AgentName } from "../core/runs";

export const defaults = {
  agent: "auto" as AgentName | "auto",
  review: true,
  rounds: 2,
  text: "standard" as "standard" | "large",
  reducedMotion: false,
  wrap: true,
};
export type Preferences = typeof defaults;
const key = "jamnik.preferences.v1";

export function parsePreferences(raw: string | null): Preferences {
  if (!raw) return defaults;
  try {
    const value = JSON.parse(raw);
    if (!value || typeof value !== "object") return defaults;
    return {
      agent: value.agent === "codex" || value.agent === "claude" ? value.agent : "auto",
      review: typeof value.review === "boolean" ? value.review : defaults.review,
      rounds:
        Number.isInteger(value.rounds) && value.rounds >= 0 && value.rounds <= 5
          ? value.rounds
          : defaults.rounds,
      text: value.text === "large" ? "large" : "standard",
      reducedMotion: value.reducedMotion === true,
      wrap: value.wrap !== false,
    };
  } catch {
    return defaults;
  }
}

export const PreferencesContext = createContext(defaults);
export function useMotionPreference() {
  const system = useReducedMotion();
  return useContext(PreferencesContext).reducedMotion || system;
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
