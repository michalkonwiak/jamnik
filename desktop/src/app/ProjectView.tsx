import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useState, type ReactNode } from "react";
import { call } from "../core/client";
import { ago, counted } from "../core/git";
import { actionLabel, memoryGroups, undoable } from "../core/memory";
import { tildify } from "../core/paths";
import type { MemoryView, Project } from "../core/protocol";
import { Button, Clause, Empty, ErrorNote, Mono, Segmented, Switch } from "../ui/kit";
import { Modal } from "../ui/Modal";
import { keys, useDoctor } from "./core";
import { Findings, findingsSummary } from "./Findings";
import { Permissions } from "./TrustPanel";

const FIELD =
  "min-w-0 rounded-[8px] border border-line-strong bg-raised px-3 text-[13px] focus-visible:outline-offset-0";

type Tab = "memory" | "permissions" | "setup";

/** What JAMNIK knows about the repository, what may run in it, and whether it is set up. */
export function ProjectView({ project, onRemoved }: { project: Project; onRemoved: () => void }) {
  const [tab, setTab] = useState<Tab>("memory");
  const [removing, setRemoving] = useState(false);
  const doctor = useDoctor(project.root);
  const remove = useMutation({
    mutationFn: () => call("projects.remove", { repo: project.root }),
    onSuccess: onRemoved,
  });
  return (
    <div className="document rise min-w-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex flex-col gap-7 pb-20">
        <header className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <h1 className="display truncate text-[30px]">{project.name}</h1>
            <Mono className="selectable break-all text-muted">{tildify(project.root)}</Mono>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Segmented
              label="Project section"
              value={tab}
              onChange={setTab}
              options={[
                { value: "memory", label: "Memory" },
                { value: "permissions", label: "Permissions" },
                { value: "setup", label: "Setup" },
              ]}
            />
            <Button variant="ghost" className="ml-auto" onClick={() => setRemoving(true)}>
              Remove from list
            </Button>
          </div>
        </header>
        {tab === "memory" && <Memory project={project} />}
        {tab === "permissions" && <Permissions root={project.root} />}
        {tab === "setup" && (
          <Clause
            title="Setup"
            aside={
              <span className="flex items-center gap-3">
                {doctor.data && findingsSummary(doctor.data)}
                <Button className="font-sans" disabled={doctor.isFetching} onClick={() => void doctor.refetch()}>
                  <RefreshCw size={13} className={doctor.isFetching ? "animate-spin" : ""} />
                  Check again
                </Button>
              </span>
            }
          >
            <Findings doctor={doctor} />
          </Clause>
        )}
        {removing && (
          <Modal title="Remove project" className="confirmation" onClose={() => setRemoving(false)}>
            <div className="flex flex-col gap-4 p-5 text-[13px] leading-relaxed">
              <p>
                {project.name} leaves the list. Its files, runs, memory, and trust stay, and come back when
                you open the repository again.
              </p>
              <ErrorNote error={remove.error} />
              <div className="flex justify-end gap-2">
                <Button onClick={() => setRemoving(false)}>Cancel</Button>
                <Button variant="primary" disabled={remove.isPending} onClick={() => remove.mutate()}>
                  Remove
                </Button>
              </div>
            </div>
          </Modal>
        )}
      </div>
    </div>
  );
}

type Change =
  | { method: "memory.confirm" | "memory.reject" | "memory.forget" | "memory.repin"; id: number }
  | { method: "memory.revert"; id: number };

function Memory({ project }: { project: Project }) {
  const client = useQueryClient();
  const repo = project.root;
  const facts = useQuery({
    queryKey: [...keys.memory(repo), "list"],
    queryFn: () => call("memory.list", { repo }),
  });
  const events = useQuery({
    queryKey: [...keys.memory(repo), "events"],
    queryFn: () => call("memory.events", { repo }),
  });
  const settle = () => {
    // Doctor reports stale facts too.
    void client.invalidateQueries({ queryKey: keys.memory(repo) });
    void client.invalidateQueries({ queryKey: keys.doctor(repo) });
  };
  const act = useMutation({
    mutationFn: (c: Change) =>
      c.method === "memory.revert"
        ? call(c.method, { repo, event_id: c.id })
        : call(c.method, { repo, memory_id: c.id }),
    onSettled: settle,
  });
  const button = (label: string, method: Exclude<Change["method"], "memory.revert">, m: MemoryView) => (
    <Button
      variant={label === "Confirm" ? "secondary" : "ghost"}
      disabled={act.isPending}
      aria-label={`${label}: ${m.claim}`}
      onClick={() => act.mutate({ method, id: m.id })}
    >
      {label}
    </Button>
  );
  const g = memoryGroups(facts.data ?? []);
  const undo = undoable(events.data ?? []);

  return (
    <>
      <p className="max-w-[62ch] text-[13px] leading-relaxed text-muted">
        Facts JAMNIK adds to a plan when they fit the request. Nothing is used until you confirm it, and a fact
        stops being used when the code it names changes.
      </p>
      <AddFact project={project} onAdded={settle} />
      <ErrorNote error={act.error ?? facts.error} />
      {facts.isPending && <Empty>Reading memory…</Empty>}
      {g.waiting.length > 0 && (
        <Clause title="Waiting for you" aside={g.waiting.length}>
          {g.waiting.map((m) => (
            <Fact key={m.id} fact={m}>
              {button("Reject", "memory.reject", m)}
              {button("Confirm", "memory.confirm", m)}
            </Fact>
          ))}
        </Clause>
      )}
      {g.stale.length > 0 && (
        <Clause title="Out of date, not used" aside={g.stale.length}>
          {g.stale.map((m) => (
            <Fact key={m.id} fact={m}>
              {button("Forget", "memory.forget", m)}
              {button("Still true", "memory.repin", m)}
            </Fact>
          ))}
        </Clause>
      )}
      {facts.data && (
        <Clause title="In use" aside={g.used.length}>
          {g.used.length === 0 && (
            <Empty>
              {facts.data.length
                ? "None yet."
                : "No facts yet. Your answers to a plan's questions appear here for you to confirm."}
            </Empty>
          )}
          {g.used.map((m) => (
            <Fact key={m.id} fact={m}>
              {button("Forget", "memory.forget", m)}
            </Fact>
          ))}
        </Clause>
      )}
      <ErrorNote error={events.error} />
      {!!events.data?.length && (
        <details>
          <summary className="cursor-pointer text-xs font-medium text-muted">
            Recent changes ({events.data.length})
          </summary>
          <ul className="mt-3 flex flex-col gap-1">
            {events.data.map((e) => (
              <li key={e.id} className="flex min-h-8 items-center gap-3 text-[12.5px]">
                <span className="min-w-0 flex-1">
                  <span className="text-muted">{actionLabel(e.action)}</span>{" "}
                  <span className="selectable wrap-anywhere">{e.after.claim}</span>
                </span>
                <span className="shrink-0 text-faint">{ago(e.at, Date.now() / 1000)}</span>
                {undo.has(e.id) && (
                  <Button
                    variant="ghost"
                    disabled={act.isPending}
                    aria-label={`Undo: ${actionLabel(e.action)} ${e.after.claim}`}
                    onClick={() => act.mutate({ method: "memory.revert", id: e.id })}
                  >
                    Undo
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function Fact({ fact: m, children }: { fact: MemoryView; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start gap-x-4 gap-y-1">
      <div className="flex min-w-[200px] flex-1 flex-col gap-0.5">
        <span className="selectable text-[13px] leading-relaxed wrap-anywhere">{m.claim}</span>
        {m.stale && <span className="text-[12px] text-running">{m.stale}</span>}
        <span className="flex flex-wrap gap-x-3 text-[11.5px] text-faint">
          {/* An answer's claim already holds its question. */}
          <span>{m.origin.startsWith("answer to:") ? "your answer to a question" : m.origin}</span>
          {m.source && <span className="font-mono text-[11px]">{m.source}</span>}
          {m.scope === "user" && <span>all projects</span>}
          {m.seen > 1 && <span>{counted(m.seen, "time")}</span>}
        </span>
      </div>
      <div className="flex shrink-0 gap-1">{children}</div>
    </div>
  );
}

function AddFact({ project, onAdded }: { project: Project; onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const [claim, setClaim] = useState("");
  const [source, setSource] = useState("");
  const [user, setUser] = useState(false);
  const add = useMutation({
    mutationFn: () =>
      call("memory.add", {
        repo: project.root,
        claim: claim.trim(),
        source: (!user && source.trim()) || null,
        user,
      }),
    onSuccess: () => {
      setClaim("");
      setSource("");
      setOpen(false);
      onAdded();
    },
  });
  if (!open)
    return (
      <div>
        <Button onClick={() => setOpen(true)}>Add a fact</Button>
      </div>
    );
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (claim.trim()) add.mutate();
      }}
    >
      <label className="flex flex-col gap-1.5">
        <span className="text-[12px] text-faint">Fact</span>
        <input
          autoFocus
          className={`${FIELD} h-9`}
          value={claim}
          maxLength={1000}
          placeholder="Prices are stored in cents."
          onChange={(e) => {
            setClaim(e.target.value);
            add.reset();
          }}
        />
      </label>
      {!user && (
        <label className="flex flex-col gap-1.5">
          <span className="text-[12px] text-faint">File it rests on, optional</span>
          <input
            className={`${FIELD} h-9 font-mono text-[12px]`}
            value={source}
            placeholder="src/money.py"
            onChange={(e) => {
              setSource(e.target.value);
              add.reset();
            }}
          />
          <span className="text-[11.5px] text-faint">The fact stops being used when this file changes.</span>
        </label>
      )}
      <Switch label="Applies to all projects" checked={user} onChange={setUser} />
      <ErrorNote error={add.error} />
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={!claim.trim() || add.isPending}>
          Save fact
        </Button>
        <Button onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  );
}
