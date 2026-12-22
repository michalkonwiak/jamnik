import { useMutation } from "@tanstack/react-query";
import { type ReactNode, useContext, useState } from "react";
import { call } from "../core/client";
import { asked, gated } from "../core/help";
import { answers, MODES } from "../core/modes";
import type { Choice, Mode, Project, RunView } from "../core/protocol";
import { actions } from "../core/runs";
import { Button, ErrorNote } from "../ui/kit";
import type { Basis } from "./Composer";
import { useProviders } from "./core";
import { ImageButton, Images, MessageField, useImages } from "./Message";
import { PreferencesContext } from "./preferences";
import type { useRunActions } from "./run-parts";
import { Drafts } from "./storage";

/** Messages typed and not sent, by run. */
const replies = new Drafts<string>("jamnik.replies");

/** The next message of a conversation, under an answer or a change. While nothing is typed, the
 * place beside it belongs to `children`: what can be done with the run as it is. */
export function FollowUp({
  project,
  run,
  act,
  onStarted,
  onTask,
  children,
}: {
  project: Project;
  run: RunView;
  act: ReturnType<typeof useRunActions>["act"];
  onStarted: (runId: number) => void;
  onTask: (text: string, mode: Mode | null, basis?: Basis) => void;
  children?: ReactNode;
}) {
  const can = actions(run);
  const { level } = useContext(PreferencesContext);
  const [text, setText] = useState(() => replies.get(String(run.id)) ?? "");
  const [images, setImages] = useState<string[]>([]);
  const [mode, setMode] = useState<Mode>(run.mode);
  const maker = useProviders().data?.find((p) => p.name === run.agent);
  const pictures = useImages(
    images,
    setImages,
    maker && !maker.sees_images ? `JAMNIK cannot send pictures to ${maker.label} yet` : null,
  );
  const write = (next: string) => {
    if (next) replies.set(String(run.id), next);
    else replies.delete(String(run.id));
    setText(next);
  };
  const sent = () => {
    write("");
    setImages([]);
  };

  // The change was taken or dropped and its copy is gone, so the conversation goes on in a new run.
  const goOn = useMutation({
    mutationFn: async (words: string) => {
      const { mode: found } = await call("route", { request: words });
      const agent = { provider: run.agent, model: run.model, effort: run.effort } as Choice;
      if (gated(level, found)) {
        onTask(words, null, { run: run.id, agent, carry: true });
        return;
      }
      const { help } = asked(level, null, found);
      const { compile_id } = await call("compile", { repo: project.root, request: words, help, basis_run: run.id });
      const { run_id } = await call("runs.start", {
        repo: project.root,
        compile_id,
        help,
        images,
        user_tools: run.user_tools,
        agent: run.agent as "claude" | "codex",
        agent_model: run.model,
        effort: run.effort,
        basis_run: run.id,
      });
      onStarted(run_id);
    },
    onSuccess: sent,
  });
  const busy = act.isPending || goOn.isPending;
  const send = () => {
    const words = text.trim();
    if (!words || busy) return;
    if (can.goOn) goOn.mutate(words);
    else act.mutate({ reply: words, images, ...(answers(run.mode) ? { mode } : {}) }, { onSuccess: sent });
  };
  const typing = text.trim() !== "" || images.length > 0;

  return (
    <>
      <Images images={images} onImages={setImages} error={pictures.error} />
      <ErrorNote error={goOn.error} />
      <MessageField
        project={project}
        provider={run.agent}
        label="Follow-up"
        value={text}
        onChange={write}
        onPictures={pictures.take}
        onSend={send}
        placeholder={answers(run.mode) ? "Ask a follow-up" : "Say what to do next"}
        box="min-w-48 flex-1"
        className="field field-sizing-content block max-h-40 min-h-9 w-full resize-none py-2 !text-[13.5px]"
      />
      <ImageButton take={pictures.take} />
      {typing ? (
        <>
          {answers(run.mode) && (
            <select
              aria-label="Kind of reply"
              value={mode}
              onChange={(e) => setMode(e.target.value as Mode)}
              className="field h-9 !text-[13px]"
            >
              {MODES.filter((m) => answers(m.mode)).map((m) => (
                <option key={m.mode} value={m.mode}>
                  {m.label}
                </option>
              ))}
            </select>
          )}
          <Button variant="primary" shortcut="⌘↵" disabled={busy || !text.trim()} onClick={send} className="!h-9">
            {goOn.isPending ? "Starting…" : "Send"}
          </Button>
        </>
      ) : (
        children
      )}
    </>
  );
}
