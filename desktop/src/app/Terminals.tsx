import { createContext, lazy, Suspense, useCallback, useContext, useState } from "react";
import { isBusy } from "../core/terminal";
import type { Project } from "../core/protocol";
import { Glyph } from "../ui/Glyph";
import { Button, ErrorNote, Quiet } from "../ui/kit";
import { Modal } from "../ui/Modal";
import { readLocal, saveLocal } from "./storage";

const Screen = lazy(() => import("./Screen"));
const HEIGHT = "jamnik.height.terminal";
const LEAST = 120;

interface Tab {
  key: number;
  root: string;
  cwd: string;
  label: string;
  /** The shell's id once it runs. */
  shell: number | null;
  error: string | null;
}

/** Opens a terminal in a folder of the open project; null outside the app window. */
export const OpenTerminal = createContext<((cwd: string, label: string) => void) | null>(null);

let next = 0;

export function useTerminals(project: Project | null) {
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [front, setFront] = useState<Record<string, number>>({});
  const [shown, setShown] = useState(false);
  const root = project?.root ?? "";
  const here = tabs.filter((t) => t.root === root);
  const active = here.find((t) => t.key === front[root]) ?? here.at(-1) ?? null;

  const open = useCallback(
    (cwd: string, label: string) => {
      const key = ++next;
      setTabs((all) => [...all, { key, root, cwd, label, shell: null, error: null }]);
      setFront((f) => ({ ...f, [root]: key }));
      setShown(true);
    },
    [root],
  );
  const toggle = () => {
    if (shown) setShown(false);
    else if (here.length) setShown(true);
    else if (project) open(project.root, project.name);
  };
  const change = (key: number, patch: Partial<Tab>) =>
    setTabs((all) => all.map((t) => (t.key === key ? { ...t, ...patch } : t)));
  const drop = (key: number) => {
    setTabs((all) => all.filter((t) => t.key !== key));
    if (here.length === 1 && here[0]!.key === key) setShown(false);
  };
  return { project, tabs, here, active, shown: shown && here.length > 0, open, toggle, change, drop, setFront, setShown };
}

/** The user's own shells, under the work. They keep running while the dock is closed, another
 * view is open, or another project is. */
export function Terminals({ at }: { at: ReturnType<typeof useTerminals> }) {
  const { project, tabs, here, active, shown } = at;
  const [chosen, setChosen] = useState(() => Number(readLocal(HEIGHT)) || 260);
  const [closing, setClosing] = useState<Tab | null>(null);
  const most = Math.max(LEAST, Math.floor(innerHeight * 0.65));
  const height = Math.min(most, Math.max(LEAST, chosen));
  const resize = (value: number) => {
    const size = Math.min(most, Math.max(LEAST, value));
    setChosen(size);
    saveLocal(HEIGHT, String(size));
  };
  const close = async (tab: Tab) => {
    if (tab.shell !== null && (await isBusy(tab.shell))) setClosing(tab);
    else at.drop(tab.key);
  };
  if (!tabs.length) return null;
  return (
    <section
      aria-label="Terminal"
      hidden={!shown}
      className={`relative shrink-0 flex-col bg-sunken ${shown ? "flex" : ""}`}
      style={{ height }}
    >
      <div
        role="separator"
        aria-label="Resize terminal"
        aria-orientation="horizontal"
        aria-valuemin={LEAST}
        aria-valuemax={most}
        aria-valuenow={height}
        tabIndex={0}
        className="grip-row"
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={(e) => {
          if (e.currentTarget.hasPointerCapture(e.pointerId)) resize(innerHeight - e.clientY);
        }}
        onKeyDown={(e) => {
          if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
          e.preventDefault();
          resize(height + (e.key === "ArrowUp" ? 16 : -16));
        }}
      />
      <div className="flex h-9 shrink-0 items-center gap-1 px-2 text-[12.5px]">
        <div role="tablist" aria-label="Terminals" className="flex min-w-0 items-center gap-1 overflow-x-auto">
          {here.map((t) => (
            <span
              key={t.key}
              className={`flex h-7 items-center ${t === active ? "font-medium text-ink" : "text-muted hover:text-ink"}`}
            >
              <button
                type="button"
                role="tab"
                aria-selected={t === active}
                title={t.cwd}
                className="h-full max-w-44 truncate pr-1 pl-2.5"
                onClick={() => at.setFront((f) => ({ ...f, [t.root]: t.key }))}
              >
                {t.label}
              </button>
              <button type="button" aria-label={`Close terminal ${t.label}`} className="icon-btn !size-6" onClick={() => void close(t)}>
                <Glyph name="cross" size={8} />
              </button>
            </span>
          ))}
        </div>
        {project && (
          <button
            type="button"
            className="icon-btn !size-7"
            aria-label="New terminal"
            title={`New terminal in ${project.name}`}
            onClick={() => at.open(project.root, project.name)}
          >
            <Glyph name="plus" size={10} />
          </button>
        )}
        <Quiet className="ml-auto pr-2" onClick={() => at.setShown(false)}>
          Hide
        </Quiet>
      </div>
      <Suspense fallback={null}>
        {tabs.map((t) =>
          t.error ? (
            <div key={t.key} hidden={!shown || t !== active} className="px-4 py-2">
              <ErrorNote error={new Error(t.error)} />
            </div>
          ) : (
            <Screen
              key={t.key}
              cwd={t.cwd}
              visible={shown && t === active}
              onStart={(shell) => at.change(t.key, { shell })}
              onEnd={() => at.drop(t.key)}
              onError={(error) => at.change(t.key, { error })}
            />
          ),
        )}
      </Suspense>
      {closing && (
        <Modal title="Close the terminal" className="confirmation" onClose={() => setClosing(null)}>
          <div className="flex flex-col gap-4 px-6 pb-6 text-[13px] leading-relaxed">
            <p>A program is still running in it. Closing the terminal ends it.</p>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setClosing(null)}>
                Keep it
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  at.drop(closing.key);
                  setClosing(null);
                }}
              >
                End it and close
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  );
}

/** A quiet way into a folder, where the app names one. */
export function TerminalHere({ cwd, label }: { cwd: string; label: string }) {
  const open = useContext(OpenTerminal);
  if (!open) return null;
  return (
    <Quiet className="self-start" onClick={() => open(cwd, label)}>
      Open a terminal here
    </Quiet>
  );
}
