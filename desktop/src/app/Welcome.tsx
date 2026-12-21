import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Project } from "../core/protocol";
import { Button, ErrorNote, Sygnet } from "../ui/kit";
import { keys } from "./core";
import { pickProject } from "./Sidebar";

const STEPS = [
  ["Describe", "Write the task the way you would ask a colleague, in any language."],
  ["Compile", "JAMNIK reads the repository and turns it into a spec: files, facts, checks."],
  ["Run", "An agent works in its own git worktree, never in your checkout."],
  ["Verify", "Your checks run before and after. Each criterion is confirmed, refuted, or inconclusive."],
  ["Deliver", "Apply the change to your checkout, uncommitted, or drop it."],
] as const;

export function Welcome({ onProject }: { onProject: (p: Project) => void }) {
  const client = useQueryClient();
  const add = useMutation({
    mutationFn: pickProject,
    onSuccess: (p) => {
      if (!p) return;
      void client.invalidateQueries({ queryKey: keys.projects });
      onProject(p);
    },
  });
  return (
    <div className="flex flex-1 items-center justify-center overflow-y-auto p-10">
      <div className="flex w-full max-w-lg flex-col gap-7">
        <div className="flex flex-col gap-3">
          <Sygnet className="size-9 text-accent" />
          <h1 className="text-[22px] font-semibold tracking-tight">
            Turn a request into verified work.
          </h1>
          <p className="text-muted">
            Open a git repository to start. JAMNIK checks your setup, compiles the task, runs a
            coding agent you already use, and shows what passed.
          </p>
        </div>
        <ol className="flex flex-col gap-2.5">
          {STEPS.map(([name, text], i) => (
            <li key={name} className="flex gap-3">
              <span className="mt-px flex size-5 shrink-0 items-center justify-center rounded-full bg-sunken font-mono text-2xs text-muted">
                {i + 1}
              </span>
              <p className="text-[13px] text-muted">
                <span className="font-medium text-ink">{name}.</span> {text}
              </p>
            </li>
          ))}
        </ol>
        <div className="flex flex-col gap-3">
          <div>
            <Button variant="primary" onClick={() => add.mutate()} disabled={add.isPending}>
              Open a repository…
            </Button>
          </div>
          <ErrorNote error={add.error} />
        </div>
      </div>
    </div>
  );
}
