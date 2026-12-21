import { open } from "@tauri-apps/plugin-dialog";
import { call } from "../core/client";
import type { Project } from "../core/protocol";

/** Ask for a folder with the native picker and register it with Core. */
export async function pickProject(): Promise<Project | null> {
  const dir = await open({ directory: true, title: "Open a repository" });
  return typeof dir === "string" ? call("projects.add", { repo: dir }) : null;
}
