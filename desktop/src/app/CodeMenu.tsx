import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import type { Project } from "../core/protocol";
import { ErrorNote, Glyph, Inching } from "../ui/kit";
import { Popover } from "../ui/Popover";
import { Trail } from "../ui/Stretch";
import { keys } from "./core";

const SHOWN = 30;

/** Which version of the code the run works on. Your files as they are, unless you pick another. */
export function CodeMenu({
  project,
  picked,
  disabled,
  onPick,
}: {
  project: Project;
  /** A branch or commit; null: the files as they are. */
  picked: string | null;
  disabled: boolean;
  onPick: (ref: string | null) => void;
}) {
  const label = picked === null ? "Your files" : picked === "HEAD" ? "Last commit" : picked;
  return (
    <Popover
      label={`Code: ${label}`}
      width={360}
      disabled={disabled}
      triggerClass="flex h-8 min-w-0 max-w-56 items-center gap-2 px-1 text-[13px] font-medium text-muted hover:text-ink disabled:opacity-50"
      trigger={
        <>
          <Glyph name="branch" size={11} className="text-faint" />
          <span className={`truncate ${picked === null ? "" : "text-ink"}`}>{label}</span>
          <Glyph name="down" size={8} className="shrink-0 text-faint" />
        </>
      }
    >
      {(close) => (
        <Versions
          project={project}
          picked={picked}
          onPick={(ref) => {
            onPick(ref);
            close();
          }}
        />
      )}
    </Popover>
  );
}

function Versions({
  project,
  picked,
  onPick,
}: {
  project: Project;
  picked: string | null;
  onPick: (ref: string | null) => void;
}) {
  const [text, setText] = useState("");
  const list = useQuery({
    queryKey: [...keys.git(project.root), "branches"],
    queryFn: () => call("git.branches", { repo: project.root }),
  });
  const term = text.trim();
  const found = (list.data ?? []).filter((b) => b.name.toLowerCase().includes(term.toLowerCase()));
  const row = (ref: string | null, title: string, does: string) => (
    <button
      key={ref ?? ""}
      type="button"
      role="radio"
      data-row
      aria-checked={picked === ref}
      onClick={() => onPick(ref)}
      className="grid w-full grid-cols-[12px_minmax(0,1fr)] gap-x-3 px-4 py-2 text-left"
    >
      <span className="pt-[5px]">{picked === ref && <Glyph name="check" size={10} />}</span>
      <span className="flex min-w-0 flex-col">
        <span className="truncate text-[13px] font-medium">{title}</span>
        <span className="truncate text-[12px] text-faint">{does}</span>
      </span>
    </button>
  );
  return (
    <div className="flex flex-col pt-1.5 pb-1.5">
      <Trail>
        <div role="radiogroup" aria-label="Code" className="flex max-h-80 flex-col overflow-y-auto">
          {!term && row(null, "Your files", "As they are now, uncommitted work included")}
          {!term && row("HEAD", "Last commit", "Without your uncommitted work")}
          {found
            .slice(0, SHOWN)
            .map((b) =>
              row(b.remote ? `${b.remote}/${b.name}` : b.name, b.remote ? `${b.remote}/${b.name}` : b.name, b.subject),
            )}
          {term && !found.some((b) => b.name === term) && row(term, term, "A tag or commit by this name")}
        </div>
      </Trail>
      {list.isPending && <Inching label="Reading branches…" className="px-4 py-2" />}
      <ErrorNote error={list.error} />
      <div className="px-4 pt-2 pb-1.5">
        <input
          aria-label="Find a branch, or name a commit"
          placeholder="Find a branch, or name a commit"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && term) onPick(found.length === 1 && !found[0]!.remote ? found[0]!.name : term);
          }}
          className="field h-8 w-full"
        />
      </div>
    </div>
  );
}
