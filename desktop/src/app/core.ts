// Core state for React: the shell's Core status, and queries keyed by repository. Run events
// from Core update the cached runs directly, so a run view never polls.
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  type CoreStatus,
  call,
  coreStatus,
  inDesktop,
  onCoreStatus,
  onNotification,
} from "../core/client";
import type { RunView } from "../core/protocol";

export const keys = {
  initialize: ["initialize"] as const,
  projects: ["projects"] as const,
  doctor: (repo: string) => ["doctor", repo] as const,
  openRuns: ["open-runs"] as const,
  runSearch: ["run-search"] as const,
  memory: (repo: string) => ["memory", repo] as const,
  runs: (repo: string) => ["runs", repo] as const,
  providers: ["providers"] as const,
  settings: ["settings"] as const,
  usage: ["usage"] as const,
  limits: ["limits"] as const,
  pulls: (repo: string) => ["pulls", repo] as const,
  git: (repo: string) => ["git", repo] as const,
  trust: (repo: string) => ["trust", repo] as const,
};

export function useCoreStatus(): CoreStatus | null {
  const [status, setStatus] = useState<CoreStatus | null>(null);
  useEffect(() => {
    if (!inDesktop) return;
    let live = true;
    const unlisten = onCoreStatus((s) => live && setStatus(s));
    // The shell may have reported before this window listened.
    void coreStatus().then((s) => live && s && setStatus((now) => now ?? s));
    return () => {
      live = false;
      void unlisten.then((f) => f());
    };
  }, []);
  return status;
}

export function useInitialize(ready: boolean) {
  return useQuery({
    queryKey: keys.initialize,
    queryFn: () => call("initialize", {}),
    enabled: ready,
    staleTime: Infinity,
  });
}

/** Apply every `run.event` to the cached run list of its repository. `onEnd` hears about a run
 * that stopped working, in any project. */
export function useRunEvents(ready: boolean, onEnd: (run: RunView) => void) {
  const client = useQueryClient();
  const ended = useRef(onEnd);
  useEffect(() => {
    ended.current = onEnd;
  });
  useEffect(() => {
    if (!ready) return;
    const working = new Set<number>();
    const unlisten = onNotification("run.event", ({ run }) => {
      const key = keys.runs(run.repo);
      const before = client.getQueryData<RunView[]>(key)?.find((r) => r.id === run.id);
      if (before?.status === "running" && !before.interrupted) working.add(run.id);
      client.setQueryData<RunView[]>(key, (runs) => {
        // A list not read yet stays unread: one run is not the project's history.
        if (!runs) return undefined;
        const at = runs.findIndex((r) => r.id === run.id);
        return at === -1 ? [run, ...runs] : runs.map((r) => (r.id === run.id ? run : r));
      });
      if (run.status === "running" && !run.interrupted) working.add(run.id);
      else {
        void client.invalidateQueries({ queryKey: keys.usage });
        void client.invalidateQueries({ queryKey: keys.openRuns });
        void client.invalidateQueries({ queryKey: keys.doctor(run.repo) });
        // Taking or dropping a finished run is an event too, but not its end.
        if (working.delete(run.id)) ended.current(run);
      }
    });
    return () => void unlisten.then((f) => f());
  }, [ready, client]);
}

export function useRuns(repo: string | null) {
  return useQuery({
    queryKey: keys.runs(repo ?? ""),
    queryFn: () => call("runs.list", { repo: repo! }),
    enabled: repo !== null,
  });
}

/** Runs in any project that still work or wait for the user to take or drop them. */
export function useOpenRuns(ready: boolean) {
  return useQuery({
    queryKey: keys.openRuns,
    queryFn: () => call("runs.open", {}),
    enabled: ready,
  });
}

/** Search the whole history, in one project or in all of them. */
export function useRunSearch(query: string, repo: string | null, enabled = true) {
  const text = query.trim().slice(0, 200);
  return useQuery({
    queryKey: [...keys.runSearch, repo, text],
    queryFn: () => call("runs.search", { query: text, repo }),
    enabled: enabled && text.length > 1,
    placeholderData: keepPreviousData,
  });
}

/** What the installed agent CLIs offer. Asking them starts processes, so the answer is kept. */
export function useProviders(enabled = true) {
  return useQuery({
    queryKey: keys.providers,
    queryFn: () => call("providers.list", {}),
    staleTime: 10 * 60_000,
    enabled,
  });
}

/** Which model each role uses: globally, and for `repo`. */
export function useModelSettings(repo: string | null) {
  return useQuery({
    queryKey: [...keys.settings, repo ?? ""],
    queryFn: () => call("settings.get", { repo }),
    staleTime: Infinity,
  });
}

export function useDoctor(repo: string | null) {
  return useQuery({
    queryKey: keys.doctor(repo ?? ""),
    queryFn: () => call("doctor", { repo: repo! }),
    enabled: repo !== null,
    staleTime: 60_000,
  });
}

/** The checkout's state. The editor, the terminal, and agents change it too, so it is read again
 * every few seconds while it is on screen. */
export function useGitStatus(repo: string) {
  return useQuery({
    queryKey: [...keys.git(repo), "status"],
    queryFn: () => call("git.status", { repo }),
    refetchInterval: 4000,
  });
}
