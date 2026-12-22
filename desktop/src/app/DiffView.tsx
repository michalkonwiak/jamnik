import { useMemo, useState } from "react";
import { type DiffFile, parseDiff } from "../core/diff";
import { OutputRows } from "../ui/Output";
import { type OpenAt, OpenButton } from "./OpenFile";
import { Empty, Glyph } from "../ui/kit";

const COLLAPSE_OVER = 400;

const ROW = {
  add: "bg-confirmed-soft",
  del: "bg-refuted-soft",
  ctx: "",
  hunk: "bg-ink/6 text-faint",
  meta: "text-faint",
} as const;

const SIGN = { add: "+", del: "−", ctx: " ", hunk: "", meta: "" } as const;

export function DiffView({
  text,
  truncated,
  empty = "No changes against the base commit.",
  open,
}: {
  text: string;
  truncated: boolean;
  empty?: string;
  /** For a diff of files that are there to open. */
  open?: OpenAt;
}) {
  const files = useMemo(() => parseDiff(text), [text]);
  if (files.length === 0) return <Empty>{empty}</Empty>;
  return (
    <div className="flex flex-col gap-7">
      {files.map((f) => (
        <FileDiff key={f.path} file={f} openFile={open} />
      ))}
      {truncated && (
        <p className="text-[12px] text-running">
          The diff is too large to show in full.
        </p>
      )}
    </div>
  );
}

/** The first line a change touches, to land on in the editor. */
export const firstChange = (file: DiffFile) =>
  file.lines.find((l) => l.kind === "add")?.new ?? file.lines.find((l) => l.new !== null)?.new ?? 1;

function FileDiff({ file, openFile }: { file: DiffFile; openFile?: OpenAt }) {
  const [open, setOpen] = useState(file.lines.length <= COLLAPSE_OVER);
  return (
    <section className="min-w-0">
      <div className="flex items-center gap-1 pb-2">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex min-w-0 flex-1 items-center gap-3 text-left"
      >
        <Glyph
          name="right"
          size={8}
          className={`text-faint transition-transform duration-150 ${open ? "rotate-90" : ""}`}
        />
        <span className="selectable min-w-0 truncate font-mono text-[11.5px]">{file.path}</span>
        {file.status !== "modified" && <span className="text-[12px] text-faint">{file.status}</span>}
        <span className="ml-auto flex shrink-0 gap-2.5 font-mono text-[11px]">
          <span className="text-confirmed">+{file.added}</span>
          <span className="text-refuted">−{file.removed}</span>
        </span>
      </button>
      {openFile && file.status !== "deleted" && (
        <OpenButton path={file.path} line={firstChange(file)} open={openFile} />
      )}
      </div>
      {open && <DiffLines file={file} />}
    </section>
  );
}

/** A file's lines. With `action`, each hunk can be staged or unstaged on its own. */
export function DiffLines({
  file,
  action,
  tall,
}: {
  file: DiffFile;
  /** The only thing on the page, so it may fill it. */
  tall?: boolean;
  action?: { label: string; disabled: boolean; onHunk: (index: number) => void };
}) {
  const rows = useMemo(() => {
    let hunk = -1;
    return file.lines.map((line) => ({ ...line, index: line.kind === "hunk" ? ++hunk : -1 }));
  }, [file]);
  return (
    <div className="bg-raised font-mono text-[11px] leading-[21px]">
      <OutputRows
        rows={rows}
        tall={tall}
        label={`Changes to ${file.path}`}
        render={(line) => (
          <div className={`grid grid-cols-[6ch_6ch_2ch_minmax(0,1fr)_auto] ${ROW[line.kind]}`}>
            <span className="pr-2 text-right text-faint">{line.old}</span>
            <span className="pr-2 text-right text-faint">{line.new}</span>
            <span
              className={line.kind === "add" ? "text-confirmed" : line.kind === "del" ? "text-refuted" : ""}
            >
              {SIGN[line.kind]}
            </span>
            <span className="selectable pr-3 whitespace-pre-wrap [overflow-wrap:anywhere]">
              {line.text || " "}
            </span>
            {action && line.kind === "hunk" && (
              <button
                type="button"
                disabled={action.disabled}
                onClick={() => action.onHunk(line.index)}
                className="link px-3 font-sans text-[12px] tracking-normal text-ink disabled:opacity-50"
              >
                {action.label}
              </button>
            )}
          </div>
        )}
      />
    </div>
  );
}
