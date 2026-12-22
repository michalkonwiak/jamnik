import { FolderOpen, ArrowUpRight } from "lucide-react";
import character from "../../../assets/brand/character.svg";
import { Button, ErrorNote, Sygnet } from "../ui/kit";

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
  return (
    <div className="flex-1 overflow-y-auto">
      <div className="welcome rise mx-auto my-0 flex min-h-full max-w-[1060px] items-center justify-between gap-8 p-[6%]">
        <div className="max-w-[430px]">
          <div className="mb-9 flex items-center gap-2">
            <Sygnet className="w-14" />
            <span className="wordmark">JAMNIK</span>
          </div>
          <h1 className="display text-[clamp(34px,4.2vw,52px)]">Open a project</h1>
          <p className="mt-4 mb-7 text-[15px] leading-relaxed text-muted">
            Choose a local Git repository to plan your first change. You can review the plan before any agent
            runs.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" size="lg" onClick={onOpen} disabled={pending} shortcut="⌘O">
              <FolderOpen size={17} />
              {pending ? "Opening…" : "Open repository"}
            </Button>
            <Button variant="ghost" size="lg" onClick={onGuide}>
              How it works <ArrowUpRight size={14} />
            </Button>
          </div>
          <div className="mt-4">
            <ErrorNote error={error} />
          </div>
          <p className="mt-4 max-w-[36ch] text-xs leading-relaxed text-faint">
            Planning is local. Running a task uses your Claude Code or Codex account.
          </p>
        </div>
        <img
          src={character}
          alt=""
          width="320"
          height="300"
          className="welcome-art h-auto w-[40%] max-w-80"
        />
      </div>
    </div>
  );
}
