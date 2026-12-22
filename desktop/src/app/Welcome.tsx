import { useState } from "react";
import { useWidth } from "../ui/Dog";
import { Button, Dog, ErrorNote } from "../ui/kit";

/** The first screen. The dachshund's nose follows the pointer: this is what the app is about. */
export function Welcome({
  onGuide,
  onOpen,
  pending,
  error,
}: {
  onGuide: () => void;
  onOpen: () => void;
  pending: boolean;
  error: Error | null;
}) {
  const [track, width] = useWidth<HTMLDivElement>();
  const [nose, setNose] = useState<number | null>(null);
  const tall = Math.max(84, Math.min(width * 0.17, 210));
  return (
    <div
      className="flex flex-1 flex-col overflow-x-hidden overflow-y-auto"
      onPointerMove={(e) => setNose(e.clientX - track.current!.getBoundingClientRect().left)}
    >
      <div className="flex flex-1 flex-col justify-center px-[7%] py-10">
        <h1 className="display text-[clamp(38px,7.4vw,104px)]">Open a project</h1>
        <p className="mt-5 max-w-[46ch] text-[15px] leading-relaxed text-muted">
          Choose a local Git repository to plan your first change. You review the plan before any agent runs, and the
          evidence before you take its work.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-2">
          <Button variant="primary" size="lg" onClick={onOpen} disabled={pending} shortcut="⌘O">
            {pending ? "Opening…" : "Open repository"}
          </Button>
          <Button variant="ghost" size="lg" onClick={onGuide}>
            How it works
          </Button>
        </div>
        <div className="mt-4 max-w-xl empty:hidden">
          <ErrorNote error={error} />
        </div>
      </div>
      <div ref={track} className="mx-[7%] shrink-0">
        {width > 0 && (
          <Dog
            height={tall}
            at={0}
            reach={Math.min(width, nose ?? width * 0.62)}
            mood={pending ? "walking" : "still"}
            className="translate-y-px"
          />
        )}
      </div>
      <p className="shrink-0 border-t border-line-strong px-[7%] py-4 text-[12.5px] text-faint">
        Planning is local. Running a task uses your Claude Code or Codex account.
      </p>
    </div>
  );
}
