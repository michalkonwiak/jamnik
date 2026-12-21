import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { call } from "./core/client";
import { CoreGate } from "./app/CoreGate";
import { Composer } from "./app/Composer";
import { keys, useCoreStatus, useInitialize, useRunEvents } from "./app/core";
import { RunPanel } from "./app/RunPanel";
import { Sidebar } from "./app/Sidebar";
import { Welcome } from "./app/Welcome";
import { PROTOCOL, type Project } from "./core/protocol";

const LAST_PROJECT = "jamnik.project";

export type View = { kind: "new" } | { kind: "run"; id: number };

export function App() {
  const status = useCoreStatus();
  const ready = status?.state === "ready";
  const init = useInitialize(ready);
  useRunEvents(ready);

  // The open project survives a restart; it is the root path, resolved against Core's list.
  const [root, setRoot] = useState<string | null>(() => localStorage.getItem(LAST_PROJECT));
  const [view, setView] = useState<View>({ kind: "new" });

  // A major protocol change means this app and Core disagree on the contract.
  const compatible = init.data?.protocol.split(".")[0] === PROTOCOL.split(".")[0];
  const connected = ready && init.isSuccess && compatible;
  const projects = useQuery({
    queryKey: keys.projects,
    queryFn: () => call("projects.list", {}),
    enabled: connected,
  });
  // Nothing remembered (first start, or the project was removed): open the newest one.
  const project =
    projects.data?.find((p) => p.root === root) ?? projects.data?.at(-1) ?? null;
  const setProject = (p: Project | null) => {
    setRoot(p?.root ?? null);
    if (p) localStorage.setItem(LAST_PROJECT, p.root);
    else localStorage.removeItem(LAST_PROJECT);
  };

  const open = project !== null;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey && e.key.toLowerCase() === "n" && open) {
        e.preventDefault();
        setView({ kind: "new" });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="flex h-full">
      <Sidebar
        connected={connected}
        status={status}
        init={init.data}
        projects={projects.data}
        project={project}
        onProject={(p) => {
          setProject(p);
          setView({ kind: "new" });
        }}
        view={view}
        onView={setView}
      />
      <main className="flex min-w-0 flex-1 flex-col bg-surface">
        <div data-tauri-drag-region className="h-11 shrink-0" />
        {!connected ? (
          <CoreGate status={status} init={init} />
        ) : project === null ? (
          <Welcome onProject={setProject} />
        ) : view.kind === "new" ? (
          <Composer
            key={project.root}
            project={project}
            onStarted={(id) => setView({ kind: "run", id })}
          />
        ) : (
          <RunPanel key={`${project.root}#${view.id}`} project={project} runId={view.id} />
        )}
      </main>
    </div>
  );
}
