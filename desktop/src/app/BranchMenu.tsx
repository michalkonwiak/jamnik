import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import { ago } from "../core/git";
import type { GitStatus, Project } from "../core/protocol";
import { Button, Empty, ErrorNote, Glyph, Inching } from "../ui/kit";
import { Popover } from "../ui/Popover";
import { Trail } from "../ui/Stretch";
import { keys } from "./core";

const SHOWN = 40;

/** Switch to a branch or start one. Uncommitted changes come along, or git refuses. */
export function BranchMenu({
  project,
  status,
  onChanged,
}: {
  project: Project;
  status: GitStatus;
  onChanged: (s: GitStatus) => void;
}) {
  return (
    <Popover
      label={`Branch: ${status.branch ?? "detached"}`}
      width={360}
      triggerClass="flex h-8 min-w-0 max-w-full items-center gap-2.5 text-[14px] font-semibold"
      trigger={
        <>
          <Glyph name="branch" className="text-faint" />
          <span className="truncate">{status.branch ?? `detached at ${status.head?.slice(0, 8)}`}</span>
          <Glyph name="down" size={8} className="text-faint" />
        </>
      }
    >
      {(close) => (
        <Branches
          project={project}
          onDone={(s) => {
            onChanged(s);
            close();
          }}
        />
      )}
    </Popover>
  );
}

function Branches({ project, onDone }: { project: Project; onDone: (s: GitStatus) => void }) {
  const [name, setName] = useState("");
  const list = useQuery({
    queryKey: [...keys.git(project.root), "branches"],
    queryFn: () => call("git.branches", { repo: project.root }),
  });
  const go = useMutation({
    mutationFn: (p: { branch: string; create: boolean }) => call("git.switch", { repo: project.root, ...p }),
    onSuccess: onDone,
  });
  const term = name.trim();
  const found = (list.data ?? []).filter((b) => b.name.toLowerCase().includes(term.toLowerCase()));
  const exists = list.data?.some((b) => b.name === term);
  return (
    <div className="flex flex-col gap-3 pt-3 pb-1.5">
      <form
        className="flex gap-2 px-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (term) go.mutate({ branch: term, create: !exists });
        }}
      >
        <input
          autoFocus
          aria-label="Find or create a branch"
          placeholder="Find or create a branch"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="field h-8 flex-1"
        />
        {term && (
          <Button type="submit" disabled={go.isPending || !list.data}>
            {exists ? "Switch" : "Create"}
          </Button>
        )}
      </form>
      <ErrorNote error={go.error ?? list.error} />
      {list.isPending && <Inching label="Reading branches…" className="px-3" />}
      <Trail className="max-h-72 overflow-y-auto">
      <ul className="flex flex-col">
        {found.slice(0, SHOWN).map((b) => (
          <li key={`${b.remote}/${b.name}`}>
            <button
              type="button"
              data-row
              aria-current={b.current ? "true" : undefined}
              disabled={b.current || b.worktree !== null || go.isPending}
              title={b.worktree ? `Open in ${b.worktree}` : b.subject}
              onClick={() => go.mutate({ branch: b.name, create: false })}
              className="flex w-full items-baseline gap-3 px-3 py-1.5 text-left text-[13px] disabled:text-faint"
            >
              <span className="truncate">{b.name}</span>
              <span className="ml-auto shrink-0 text-[12px] text-faint">
                {b.current
                  ? "current"
                  : b.worktree
                    ? "open elsewhere"
                    : b.remote
                      ? `on ${b.remote}`
                      : ago(b.at, Date.now() / 1000)}
              </span>
            </button>
          </li>
        ))}
      </ul>
      </Trail>
      {found.length > SHOWN && (
        <div className="px-3 pb-2">
          <Empty>Type to narrow down {found.length} branches.</Empty>
        </div>
      )}
    </div>
  );
}
