import { FolderOpen } from "lucide-react";
import character from "../../../assets/brand/character.svg";
import { Button, ErrorNote, Sygnet } from "../ui/kit";

export function Welcome({
  onOpen,
  pending,
  error,
}: {
  onOpen: () => void;
  pending: boolean;
  error: Error | null;
}) {
  return (
    <div className="flex-1 overflow-y-auto">
      <div className="welcome rise mx-auto my-0 flex min-h-full max-w-[920px] items-center justify-between gap-8 p-[6%]">
        <div className="max-w-[390px]">
          <div className="mb-9 flex items-center gap-2">
            <Sygnet className="w-14" />
            <span className="wordmark">JAMNIK</span>
          </div>
          <h1 className="display text-[clamp(34px,4.2vw,52px)]">Open a project</h1>
          <p className="mt-4 mb-7 text-[15px] leading-relaxed text-muted">
            Choose a local Git repository. Describe your change, review the spec, then run Claude Code or
            Codex in a separate worktree.
          </p>
          <Button variant="primary" size="lg" onClick={onOpen} disabled={pending} shortcut="⌘O">
            <FolderOpen size={17} />
            {pending ? "Opening…" : "Open repository"}
          </Button>
          <div className="mt-4">
            <ErrorNote error={error} />
          </div>
          <p className="mt-4 max-w-[36ch] text-xs leading-relaxed text-faint">
            Runs count against your agent account limits. JAMNIK sends no telemetry.
          </p>
        </div>
        <img src={character} alt="" className="w-[40%] max-w-80" />
      </div>
    </div>
  );
}
