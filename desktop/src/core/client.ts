// The only path from the UI to JAMNIK Core: allow-listed JSON-RPC calls through the Tauri
// shell, typed by the generated contract in ./protocol.ts.
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import type { Methods, Notifications } from "./protocol";

export type CoreStatus =
  | { state: "starting"; command: string }
  | { state: "ready"; command: string }
  | { state: "missing"; tried: string[] }
  | { state: "outdated"; command: string }
  | { state: "stopped"; command: string; reason: string };

/** Core declined the request; the message says why and is safe to show. */
export const REFUSED = -32001;
/** The desktop shell failed before Core answered (Core missing, stopped, or timed out). */
export const SHELL = -32000;

export class CoreError extends Error {
  constructor(
    readonly code: number,
    message: string,
  ) {
    super(message);
  }
}

/** False in a plain browser tab (`pnpm dev` without Tauri): there is no Core to talk to. */
export const inDesktop = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function call<M extends keyof Methods>(
  method: M,
  params: Methods[M]["params"],
): Promise<Methods[M]["result"]> {
  if (!inDesktop) throw new CoreError(SHELL, "JAMNIK Core is only reachable from the desktop app");
  try {
    return await invoke<Methods[M]["result"]>("core_call", { method, params });
  } catch (e) {
    const err = e as { code?: number; message?: string };
    throw new CoreError(err.code ?? SHELL, err.message ?? String(e));
  }
}

export function onNotification<N extends keyof Notifications>(
  method: N,
  handler: (params: Notifications[N]) => void,
): Promise<UnlistenFn> {
  return listen<{ method?: string; params?: unknown }>("core://notification", (event) => {
    if (event.payload.method === method) handler(event.payload.params as Notifications[N]);
  });
}

export async function coreStatus(): Promise<CoreStatus | null> {
  return inDesktop ? invoke<CoreStatus | null>("core_status") : null;
}

export function onCoreStatus(handler: (status: CoreStatus) => void): Promise<UnlistenFn> {
  return listen<CoreStatus>("core://status", (event) => handler(event.payload));
}

export function restartCore(): Promise<void> {
  return invoke("core_restart");
}
