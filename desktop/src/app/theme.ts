// Light, dark, or follow the system. The choice is applied to the page and to the native
// window chrome, and remembered.
import { getCurrentWindow } from "@tauri-apps/api/window";
import { useEffect, useState } from "react";
import { inDesktop } from "../core/client";

export type ThemePref = "system" | "light" | "dark";
const KEY = "jamnik.theme";

function systemDark(): boolean {
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function apply(pref: ThemePref) {
  const dark = pref === "dark" || (pref === "system" && systemDark());
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  if (inDesktop) void getCurrentWindow().setTheme(pref === "system" ? null : pref);
}

export function readTheme(): ThemePref {
  const saved = localStorage.getItem(KEY);
  return saved === "light" || saved === "dark" ? saved : "system";
}

/** Call once before the first render so the page never flashes the wrong theme. */
export function applySavedTheme() {
  apply(readTheme());
}

export function useTheme(): [ThemePref, (pref: ThemePref) => void] {
  const [pref, setPref] = useState<ThemePref>(readTheme);
  useEffect(() => {
    apply(pref);
    if (pref !== "system") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const follow = () => apply("system");
    media.addEventListener("change", follow);
    return () => media.removeEventListener("change", follow);
  }, [pref]);
  return [
    pref,
    (next) => {
      localStorage.setItem(KEY, next);
      setPref(next);
    },
  ];
}
