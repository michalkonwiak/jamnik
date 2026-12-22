import { useDeferredValue, useState } from "react";
import { modeInfo } from "../core/modes";
import type { Project, RunBrief, RunView } from "../core/protocol";
import { statusLabel, statusTone, waits } from "../core/runs";
import { Button, Empty, ErrorNote, Glyph, Inching, Mark } from "../ui/kit";
import { type MenuItem, useMenu } from "../ui/Menu";
import { carry } from "../ui/motion";
import { Trail } from "../ui/Stretch";
import { useRunSearch, type useRuns } from "./core";
import { useMotionPreference } from "./preferences";

/** Core lists this many of a project's latest runs. */
const LISTED = 50;

/** Runs in the order they concern the user: a decision to make, work under way, then the past. */
function sorted(runs: RunView[]) {
  const working = runs.filter((r) => !r.closed && r.status === "running" && !r.interrupted);
  const waiting = runs.filter(waits);
  return [
    { title: "Needs you", runs: waiting },
    { title: "Working", runs: working },
    { title: "Done", runs: runs.filter((r) => !working.includes(r) && !waits(r)) },
  ].filter((g) => g.runs.length);
}

export function Runs({
  project,
  runs,
  open,
  onOpen,
  onReuse,
}: {
  project: Project;
  runs: ReturnType<typeof useRuns>;
  /** The run on screen; null is the new task. */
  open: number | null;
  onOpen: (id: number | null) => void;
  onReuse: (request: string) => void;
}) {
  const still = useMotionPreference();
  const [menu, openMenu] = useMenu();
  const [filter, setFilter] = useState("");
  const term = filter.trim().toLowerCase();
  const matches = runs.data?.filter((r) =>
    [`#${r.id}`, r.intent, r.agent, r.model, ...r.models, statusLabel(r)].join(" ").toLowerCase().includes(term),
  );
  // The list holds the latest runs; older ones are found by Core.
  const older = useRunSearch(useDeferredValue(term), project.root, (runs.data?.length ?? 0) >= LISTED);
  const listed = new Set(runs.data?.map((r) => r.id));
  const history = term ? (older.data?.filter((r) => !listed.has(r.id)) ?? []) : [];

  const row = (r: RunBrief & Partial<RunView>) => {
    const items: MenuItem[] = [
      { label: "Open", onSelect: () => onOpen(r.id) },
      { label: "Use as a new request", disabled: !r.intent, onSelect: () => onReuse(r.intent!) },
    ];
    if (r.branch && !r.closed)
      items.push({ label: "Copy branch name", onSelect: () => void navigator.clipboard.writeText(r.branch!) });
    return (
      <button
        key={r.id}
        type="button"
        data-row
        aria-current={open === r.id ? "page" : undefined}
        onClick={(e) => carry(e.currentTarget.querySelector<HTMLElement>("[data-title]"), still, () => onOpen(r.id))}
        onContextMenu={(e) => openMenu(e, items)}
        className="grid w-full grid-cols-[12px_minmax(0,1fr)] gap-x-3 px-4 py-2.5 text-left"
      >
        <Mark tone={r.closed ? "neutral" : statusTone(r)} className="mt-1" />
        <span className="flex min-w-0 flex-col">
          <span data-title className={`w-fit max-w-full truncate text-[13px] ${r.closed || r.status === "answered" ? "text-muted" : "font-medium"}`}>
            {r.intent ?? `Run ${r.id}`}
          </span>
          <span className="flex gap-2 text-[12px] text-faint">
            <span>{statusLabel(r)}</span>
            {r.mode !== "implement" && <span>{modeInfo(r.mode).label}</span>}
            <span >#{r.id}</span>
          </span>
        </span>
      </button>
    );
  };

  return (
    <nav aria-label="Runs" className="pane flex h-full min-h-0 flex-col overflow-y-auto pb-4">
      <Trail>
        <button
          type="button"
          data-row
          aria-current={open === null ? "page" : undefined}
          onClick={() => onOpen(null)}
          className="grid h-12 w-full grid-cols-[12px_minmax(0,1fr)_auto] items-center gap-x-3 px-4 text-left text-[13px] font-semibold"
        >
          <Glyph name="plus" />
          New task
          <kbd className="font-sans text-[11.5px] font-normal text-faint">⌘N</kbd>
        </button>
        {runs.data && runs.data.length > 5 && (
          <label className="mx-4 my-2 flex items-center gap-3 text-faint focus-within:text-ink">
            <Glyph name="search" />
            <input
              type="search"
              aria-label="Filter runs"
              placeholder="Filter runs"
              className="field -ml-1 h-8 flex-1 text-ink"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </label>
        )}
        {runs.error && (
          <div className="flex flex-col gap-2 p-4">
            <ErrorNote error={runs.error} />
            <Button onClick={() => void runs.refetch()}>Retry loading runs</Button>
          </div>
        )}
        {runs.isPending && <Inching label="Loading runs…" className="p-4" />}
        {sorted(matches ?? []).map((g) => (
          <section key={g.title} aria-label={g.title}>
            <h2 className="flex gap-2 px-4 pt-5 pb-1.5 text-[12px] text-faint">
              {g.title}
              {g.title === "Needs you" && <span >{g.runs.length}</span>}
            </h2>
            {g.runs.map(row)}
          </section>
        ))}
        {history.length > 0 && (
          <section aria-label="Earlier">
            <h2 className="px-4 pt-5 pb-1.5 text-[12px] text-faint">Earlier</h2>
            {history.map(row)}
          </section>
        )}
      </Trail>
      <div className="px-4 pt-3">
        {runs.data?.length === 0 && <Empty>No runs yet. The first one appears here when an agent starts.</Empty>}
        {term && !matches?.length && !history.length && !older.isFetching && <Empty>No matching runs</Empty>}
      </div>
      {menu}
    </nav>
  );
}
