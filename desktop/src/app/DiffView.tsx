import { useMemo, useState } from "react";
import { type DiffFile, parseDiff } from "../core/diff";
import { OutputRows } from "../ui/Output";
import { Empty } from "../ui/kit";

const COLLAPSE_OVER = 400;

const ROW = {
  add: "bg-confirmed-soft/70",
  del: "bg-refuted-soft/70",
  ctx: "",
  hunk: "bg-sunken/80 text-faint",
  meta: "text-faint",
} as const;

const SIGN = { add: "+", del: "−", ctx: " ", hunk: "", meta: "" } as const;

export function DiffView({ text, truncated }: { text: string; truncated: boolean }) {
  const files = useMemo(() => parseDiff(text), [text]);
  if (files.length === 0) return <Empty>No changes against the base commit.</Empty>;
  return (
    <div className="flex flex-col gap-4">
      {files.map((f) => (
        <FileDiff key={f.path} file={f} />
      ))}
      {truncated && (
        <p className="font-mono text-[11px] text-running">
          The diff is too large to show in full. Review the rest in the run's worktree.
        </p>
      )}
    </div>
  );
}

function FileDiff({ file }: { file: DiffFile }) {
  const [open, setOpen] = useState(file.lines.length <= COLLAPSE_OVER);
  return (
    <section className="overflow-hidden rounded-[10px] border border-line bg-raised">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex w-full items-center gap-3 border-b border-line bg-surface px-3.5 py-2 text-left"
      >
        <svg
          viewBox="0 0 16 16"
          className={`size-3 text-faint transition-transform ${open ? "rotate-90" : ""}`}
          aria-hidden
        >
          <path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" />
        </svg>
        <span className="selectable truncate font-mono text-[12px]">{file.path}</span>
        {file.status !== "modified" && (
          <span className="font-mono text-[10.5px] text-faint uppercase">{file.status}</span>
        )}
        <span className="ml-auto flex gap-2 font-mono text-[11px]">
          <span className="text-confirmed">+{file.added}</span>
          <span className="text-refuted">−{file.removed}</span>
        </span>
      </button>
      {open && (
        <div className="font-mono text-[12px] leading-[21px]">
          <OutputRows
            rows={file.lines}
            label={`Changes to ${file.path}`}
            render={(line) => (
              <div className={`grid grid-cols-[6ch_6ch_2ch_minmax(0,1fr)] ${ROW[line.kind]}`}>
                <span className="pr-2 text-right text-faint">{line.old}</span>
                <span className="pr-2 text-right text-faint">{line.new}</span>
                <span className={line.kind === "add" ? "text-confirmed" : line.kind === "del" ? "text-refuted" : ""}>
                  {SIGN[line.kind]}
                </span>
                <span className="selectable pr-3 whitespace-pre-wrap [overflow-wrap:anywhere]">{line.text || " "}</span>
              </div>
            )}
          />
        </div>
      )}
    </section>
  );
}
