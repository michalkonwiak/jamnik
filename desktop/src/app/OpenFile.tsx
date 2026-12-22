import { useMutation, useQuery } from "@tanstack/react-query";
import { type ReactNode, useContext, useMemo } from "react";
import { call } from "../core/client";
import { type Place, placeIn } from "../core/files";
import type { Project, RunView } from "../core/protocol";
import { ErrorNote, Glyph } from "../ui/kit";
import { Markdown } from "../ui/Markdown";
import { PreferencesContext } from "./preferences";

export function useEditors() {
  return useQuery({ queryKey: ["editors"], queryFn: () => call("editor.list", {}), staleTime: 60_000 });
}

export type OpenAt = (path: string, line?: number) => void;

/** Opens files in the user's editor: the project's own, or a run's copy while it has one. */
export function useOpenFile(project: Project, runId: number | null = null): [open: OpenAt, failed: ReactNode] {
  const { editor } = useContext(PreferencesContext);
  const { mutate, error } = useMutation({
    mutationFn: ({ path, line }: Place) =>
      call("editor.open", { repo: project.root, path, line, run_id: runId, editor }),
  });
  const open = useMemo<OpenAt>(() => (path, line = 1) => mutate({ path, line }), [mutate]);
  return [open, error && <ErrorNote error={error} />];
}

export function OpenButton({ path, line = 1, open }: { path: string; line?: number; open: OpenAt }) {
  return (
    <button
      type="button"
      className="icon-btn"
      aria-label={`Open ${path} in your editor`}
      title="Open in your editor"
      onClick={() => open(path, line)}
    >
      <Glyph name="out" size={8} />
    </button>
  );
}

/** What the agent says, with the files it names leading to the editor. */
export function Said({ project, run, text }: { project: Project; run: RunView; text: string }) {
  const [open, failed] = useOpenFile(project, run.id);
  const link = useMemo(
    () => (words: string) => {
      const place = placeIn(words, run.named, [run.worktree, run.repo]);
      return place && { title: `Open in your editor, line ${place.line}`, go: () => open(place.path, place.line) };
    },
    [run.named, run.worktree, run.repo, open],
  );
  return (
    <>
      <Markdown text={text} link={link} />
      {failed}
    </>
  );
}
