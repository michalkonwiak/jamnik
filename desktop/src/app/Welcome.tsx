import { Button, ErrorNote, Kbd } from "../ui/kit";

const STEPS = [
  ["Describe", "Write the task the way you would ask a colleague, in any language."],
  ["Compile", "JAMNIK reads the repository and writes a spec: files, facts, acceptance checks."],
  ["Run", "A coding agent you already use works in its own git worktree."],
  ["Verify", "Your checks run before and after. Every criterion is confirmed, refuted, or inconclusive."],
  ["Deliver", "Read the diff, then apply it to your checkout or drop it."],
] as const;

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
      <div className="mx-auto flex min-h-full max-w-[880px] flex-col justify-center px-10 py-14">
        <div className="eyebrow rise">Agentic engineering, with evidence</div>
        <h1 className="display rise mt-4 text-[clamp(44px,6.4vw,76px)] [animation-delay:40ms]">
          Say what should change.
          <br />
          <em className="text-accent">See whether it did.</em>
        </h1>
        <p className="rise mt-6 max-w-[540px] text-[15px] leading-relaxed text-muted [animation-delay:80ms]">
          JAMNIK turns a request into a checked spec, hands it to Claude Code or Codex in an
          isolated worktree, and shows you the evidence before anything touches your branch.
        </p>

        <div className="rise mt-9 flex items-center gap-3 [animation-delay:120ms]">
          <Button variant="primary" size="lg" onClick={onOpen} disabled={pending}>
            Open a repository…
          </Button>
          <span className="flex items-center gap-1.5 text-[12px] text-faint">
            or press <Kbd>⌘O</Kbd>
          </span>
        </div>
        <div className="mt-4 max-w-[540px]">
          <ErrorNote error={error} />
        </div>

        <ol className="rise mt-14 grid grid-cols-1 border-t border-line [animation-delay:160ms] md:grid-cols-5">
          {STEPS.map(([name, text], i) => (
            <li
              key={name}
              className="flex flex-col gap-2 border-b border-line py-4 md:border-b-0 md:border-l md:px-4 md:first:border-l-0 md:first:pl-0"
            >
              <span className="font-mono text-[10.5px] text-faint">0{i + 1}</span>
              <span className="display text-[22px]">{name}</span>
              <span className="text-[12px] leading-relaxed text-muted">{text}</span>
            </li>
          ))}
        </ol>
        <p className="mt-6 max-w-[640px] text-[11.5px] leading-relaxed text-faint">
          Local-first. JAMNIK runs on this Mac and calls only the agent CLIs you have signed in
          to. Runs use your own Claude Code or Codex account and count against its limits; JAMNIK
          never sees your credentials and sends no telemetry. JAMNIK is independent and is not
          affiliated with or endorsed by Anthropic or OpenAI.
        </p>
      </div>
    </div>
  );
}
