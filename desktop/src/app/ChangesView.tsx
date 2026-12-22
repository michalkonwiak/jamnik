import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { call } from "../core/client";
import { parseDiff } from "../core/diff";
import { ago, counted, groups, tracking } from "../core/git";
import { named } from "../core/limits";
import { tildify } from "../core/paths";
import type { ChangedFile, Commit, GitStatus, Project } from "../core/protocol";
import { actions, statusLabel, statusTone } from "../core/runs";
import { Button, Callout, Clause, Empty, ErrorNote, Fold, Glyph, Inching, Mark, Mono, Quiet, Segmented, Switch } from "../ui/kit";
import { useMenu } from "../ui/Menu";
import { Modal } from "../ui/Modal";
import { OutputText } from "../ui/Output";
import { Trail } from "../ui/Stretch";
import { BranchMenu } from "./BranchMenu";
import { OpenButton, useOpenFile } from "./OpenFile";
import { keys, useGitStatus, useRuns } from "./core";
import { DiffLines, DiffView, firstChange } from "./DiffView";
import { BackTo, DOCKED, Split, useWide } from "./layout";

/** One line in the list: a file with staged and unstaged parts has two. */
interface Row {
  file: ChangedFile;
  staged: boolean;
}

/** The user's checkout: review what changed, commit it, and push it. */
export function ChangesView({
  project,
  drafts,
  onOpenRun,
}: {
  project: Project;
  /** Unfinished commit messages by project, kept until they are used. */
  drafts: Map<string, string>;
  onOpenRun: (id: number) => void;
}) {
  const client = useQueryClient();
  const docked = useWide(DOCKED);
  const status = useGitStatus(project.root);
  const [tab, setTab] = useState<"changes" | "history">("changes");
  const [pushing, setPushing] = useState(false);
  const [picked, setPicked] = useState<{ path: string; staged: boolean } | null>(null);
  const [commit, setCommit] = useState<string | null>(null);
  const [committed, setCommitted] = useState<Commit | null>(null);
  const s = status.data;

  // A reply that carries the new status replaces the old one at once; the rest is read again.
  const settle = (next: GitStatus) => {
    client.setQueryData([...keys.git(project.root), "status"], next);
    void client.invalidateQueries({ queryKey: keys.git(project.root) });
    if (next.branch !== project.branch) void client.invalidateQueries({ queryKey: keys.projects });
  };
  const sync = useMutation({
    mutationFn: (how: "git.fetch" | "git.pull") => call(how, { repo: project.root }),
    onSuccess: settle,
  });

  const { conflicts, staged, unstaged } = groups(s?.files ?? []);
  const rows: Row[] = [
    ...conflicts.map((file) => ({ file, staged: false })),
    ...unstaged.map((file) => ({ file, staged: false })),
    ...staged.map((file) => ({ file, staged: true })),
  ];
  const at = (r: Row) => r.file.path === picked?.path && r.staged === picked.staged;
  // Staging the file on screen moves on to the next one that still needs a look.
  const shown =
    rows.find(at) ?? (docked || picked ? (rows.find((r) => !r.staged && !r.file.secret) ?? rows.find((r) => !r.file.secret)) : undefined);

  const list = !s ? (
    <div className="p-4">
      {status.isError ? (
        <div className="flex flex-col items-start gap-3">
          <ErrorNote error={status.error} />
          <Button onClick={() => void status.refetch()}>Retry reading changes</Button>
        </div>
      ) : (
        <Inching label="Reading changes…" />
      )}
    </div>
  ) : (
    <>
      <header className="flex shrink-0 flex-col gap-3 px-4 pt-3">
        <div>
          <BranchMenu project={project} status={s} onChanged={settle} />
          <p className="truncate text-[12px] text-faint">{tracking(s)}</p>
        </div>
        {(s.push || s.behind > 0) && (
          <div className="flex flex-wrap items-center gap-2">
            {s.push && s.push.commits > 0 && (
              <Button onClick={() => setPushing(true)}>
                <Glyph name="up" /> Push {counted(s.push.commits, "commit")}
              </Button>
            )}
            {s.behind > 0 && (
              <Button disabled={sync.isPending} onClick={() => sync.mutate("git.pull")}>
                <Glyph name="pull" /> Pull {s.behind}
              </Button>
            )}
            {s.push && (
              <Button disabled={sync.isPending} onClick={() => sync.mutate("git.fetch")}>
                {sync.isPending && sync.variables === "git.fetch" ? "Fetching…" : "Fetch"}
              </Button>
            )}
          </div>
        )}
        <ErrorNote error={sync.error} />
        <Segmented
          look="tabs"
          label="Section"
          value={tab}
          options={[
            { value: "changes", label: "Changes", count: s.files.length || undefined },
            { value: "history", label: "History" },
          ]}
          onChange={setTab}
        />
      </header>
      {tab === "changes" ? (
        <Files
          project={project}
          status={s}
          shown={shown}
          committed={committed}
          drafts={drafts}
          settle={settle}
          onPick={(r) => setPicked({ path: r.file.path, staged: r.staged })}
          onCommitted={setCommitted}
        />
      ) : (
        <History project={project} head={s.head} open={commit} onOpen={setCommit} />
      )}
    </>
  );

  const back = <BackTo label={tab === "changes" ? "All changes" : "History"} onClick={() => (tab === "changes" ? setPicked(null) : setCommit(null))} />;
  return (
    <>
      <h1 className="sr-only">Changes</h1>
      <Split
        list={list}
        chosen={tab === "changes" ? picked !== null && shown !== undefined : commit !== null}
        detail={
          <div className="flex min-h-full flex-col gap-5 p-[clamp(16px,2.6cqw,32px)]">
            {back}
            {tab === "history" ? (
              commit ? (
                <CommitDetail key={commit} project={project} sha={commit} />
              ) : (
                <Empty>Choose a commit to read it.</Empty>
              )
            ) : shown ? (
              <FileDetail key={`${shown.file.path} ${shown.staged}`} project={project} file={shown.file} staged={shown.staged} settle={settle} />
            ) : (
              s && <Clean project={project} status={s} onOpenRun={onOpenRun} />
            )}
          </div>
        }
      />
      {pushing && s && <PushDialog project={project} status={s} onClose={() => setPushing(false)} onPushed={settle} />}
    </>
  );
}

function Files({
  project,
  status,
  shown,
  committed,
  drafts,
  settle,
  onPick,
  onCommitted,
}: {
  project: Project;
  status: GitStatus;
  shown: Row | undefined;
  committed: Commit | null;
  drafts: Map<string, string>;
  settle: (s: GitStatus) => void;
  onPick: (r: Row) => void;
  onCommitted: (c: Commit) => void;
}) {
  const { conflicts, staged, unstaged } = groups(status.files);
  const [menu, openMenu] = useMenu();
  const move = useMutation({
    mutationFn: ({ how, paths }: { how: "git.stage" | "git.unstage"; paths: string[] }) =>
      call(how, { repo: project.root, paths }),
    onSuccess: settle,
  });
  const [discarding, setDiscarding] = useState<ChangedFile[] | null>(null);
  const putBack = useMutation({
    mutationFn: (id: string) => call("git.put_back", { repo: project.root, id }),
    onSuccess: settle,
  });
  const [openFile, openFailed] = useOpenFile(project);
  const all = (how: "git.stage" | "git.unstage", files: ChangedFile[]) =>
    move.mutate({ how, paths: files.filter((f) => !f.secret).map((f) => f.path) });

  const group = (title: string, files: ChangedFile[], isStaged: boolean, action?: { label: string; run: () => void }) =>
    files.length > 0 && (
      <section aria-label={title}>
        <header className="flex items-baseline justify-between px-4 pt-4 pb-1.5 text-[12px] text-faint">
          <h2>
            {title} <span >{files.length}</span>
          </h2>
          {action && (
            <Quiet disabled={move.isPending} onClick={action.run}>
              {action.label}
            </Quiet>
          )}
        </header>
        <ul>
          {files.map((file) => {
            const cut = file.path.lastIndexOf("/") + 1;
            const state = file.conflict ? "both changed" : STATE[(isStaged ? file.staged : file.unstaged) ?? "modified"];
            const stage = isStaged ? "Unstage" : file.conflict ? "Mark resolved" : "Stage";
            const onMove = () => move.mutate({ how: isStaged ? "git.unstage" : "git.stage", paths: [file.path] });
            const movable = !file.secret || isStaged;
            return (
              <li
                key={file.path}
                data-row
                aria-current={shown?.file.path === file.path && shown.staged === isStaged ? "true" : undefined}
                className="flex items-center"
                onContextMenu={(e) =>
                  openMenu(e, [
                    { label: stage, disabled: !movable || move.isPending, onSelect: onMove },
                    { label: "Open in your editor", disabled: file.unstaged === "deleted", onSelect: () => openFile(file.path) },
                    ...(isStaged || file.conflict
                      ? []
                      : [{ label: "Discard…", disabled: !movable, onSelect: () => setDiscarding([file]) }]),
                    { label: "Copy path", onSelect: () => void navigator.clipboard.writeText(file.path) },
                  ])
                }
              >
                <button
                  type="button"
                  disabled={file.secret}
                  aria-label={file.path}
                  title={file.old_path ? `${file.old_path} → ${file.path}` : file.path}
                  onClick={() => onPick({ file, staged: isStaged })}
                  className="flex min-w-0 flex-1 items-baseline gap-2 py-1.5 pl-4 text-left focus-visible:-outline-offset-2"
                >
                  <span className="max-w-full shrink-0 truncate text-[13px]">{file.path.slice(cut)}</span>
                  <span className="min-w-0 truncate text-[12px] text-faint">
                    {file.secret ? "may hold secrets, not shown" : [state, file.path.slice(0, Math.max(0, cut - 1))].filter(Boolean).join(", ")}
                  </span>
                </button>
                {movable && (
                  <button
                    type="button"
                    className="icon-btn"
                    disabled={move.isPending}
                    aria-label={`${stage} ${file.path}`}
                    title={stage}
                    onClick={onMove}
                  >
                    <Glyph name={isStaged ? "minus" : file.conflict ? "check" : "plus"} size={8} />
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      </section>
    );

  return (
    <>
      <div className="min-h-0 flex-1 overflow-y-auto pb-4">
        <div className="flex flex-col gap-3 px-4 pt-3 empty:hidden">
          {status.operation && (
            <Callout title={`A ${status.operation} is in progress`}>
              {conflicts.length
                ? "Resolve the conflicts in your editor, then stage the files."
                : status.operation === "merge"
                  ? "Commit to finish it."
                  : `Finish it in a terminal with git ${status.operation} --continue.`}
            </Callout>
          )}
          <ErrorNote error={move.error ?? putBack.error} />
          {openFailed}
          {committed && staged.length === 0 && (
            <Callout tone="confirmed" title={`Committed ${committed.sha.slice(0, 8)}: ${committed.subject}`} />
          )}
          {status.files.length === 0 && !status.operation && (
            <Empty>Nothing to commit. Edits in this repository appear here.</Empty>
          )}
        </div>
        <Trail follow>
          {group("Conflicts", conflicts, false)}
          {group("Not staged", unstaged, false, { label: "Stage all", run: () => all("git.stage", unstaged) })}
          {group("Staged", staged, true, { label: "Unstage all", run: () => all("git.unstage", staged) })}
        </Trail>
        {status.discarded.length > 0 && (
          <div className="px-4 pt-6">
            <Fold title="Discarded, kept" count={status.discarded.length}>
              <ul className="flex flex-col gap-2 text-[12.5px]">
                {status.discarded.map((d) => (
                  <li key={d.id} className="flex items-baseline gap-3">
                    <span className="min-w-0 flex-1 truncate" title={d.paths.join("\n")}>
                      {named(d.paths)} <span className="text-[12px] text-faint">{ago(d.at, Date.now() / 1000)}</span>
                    </span>
                    <Quiet disabled={putBack.isPending} onClick={() => putBack.mutate(d.id)}>
                      Put back
                    </Quiet>
                  </li>
                ))}
              </ul>
            </Fold>
          </div>
        )}
        {status.truncated && (
          <div className="px-4 pt-3">
            <Empty>Only the first {status.files.length} changed files are listed.</Empty>
          </div>
        )}
      </div>
      {(staged.length > 0 || (status.operation === "merge" && !conflicts.length)) && (
        <CommitBox project={project} status={status} files={staged.length} drafts={drafts} onCommitted={onCommitted} />
      )}
      {menu}
      {discarding && (
        <DiscardDialog
          project={project}
          files={discarding}
          onClose={() => setDiscarding(null)}
          onDiscarded={settle}
        />
      )}
    </>
  );
}

function DiscardDialog({
  project,
  files,
  onClose,
  onDiscarded,
}: {
  project: Project;
  files: ChangedFile[];
  onClose: () => void;
  onDiscarded: (s: GitStatus) => void;
}) {
  const discard = useMutation({
    mutationFn: () => call("git.discard", { repo: project.root, paths: files.map((f) => f.path) }),
    onSuccess: (s) => {
      onDiscarded(s);
      onClose();
    },
  });
  const removed = files.every((f) => f.untracked);
  return (
    <Modal title={`Discard ${files.length === 1 ? "this change" : counted(files.length, "change")}?`} className="confirmation" onClose={onClose}>
      <div className="flex flex-col gap-3 overflow-auto px-6 pb-6">
        <p className="leading-relaxed text-muted">
          {removed
            ? "The file is new, so it goes away. "
            : "What is not staged goes back to the staged or committed version. "}
          JAMNIK keeps a copy in this repository; Put back, under the list, brings it back.
        </p>
        <Mono className="selectable break-all text-faint">{named(files.map((f) => f.path))}</Mono>
        <ErrorNote error={discard.error} />
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="danger" disabled={discard.isPending} onClick={() => discard.mutate()}>
            Discard
          </Button>
        </div>
      </div>
    </Modal>
  );
}

const STATE = {
  added: "added",
  modified: "",
  deleted: "deleted",
  renamed: "renamed",
  typechange: "type changed",
} as const;

function FileDetail({
  project,
  file,
  staged,
  settle,
}: {
  project: Project;
  file: ChangedFile;
  staged: boolean;
  settle: (s: GitStatus) => void;
}) {
  const diff = useQuery({
    queryKey: [...keys.git(project.root), "diff", file.path, staged],
    queryFn: () => call("git.diff", { repo: project.root, path: file.path, staged }),
    refetchInterval: 4000,
  });
  const move = useMutation({
    mutationFn: (hunk: number) =>
      call("git.stage_hunks", {
        repo: project.root,
        path: file.path,
        staged,
        hunks: [hunk],
        digest: diff.data!.digest,
      }),
    onSuccess: settle,
    onError: () => void diff.refetch(),
  });
  const [openFile, openFailed] = useOpenFile(project);
  const [discarding, setDiscarding] = useState(false);
  const parsed = useMemo(() => parseDiff(diff.data?.text ?? "")[0], [diff.data?.text]);
  if (diff.error && !diff.data) return <ErrorNote error={diff.error} />;
  if (!diff.data)
    return <Inching label="Reading the diff…" />;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <header className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 className="selectable min-w-0 font-mono text-[12.5px] break-all">{file.path}</h2>
        {parsed && !file.conflict && (
          <span className="flex gap-2.5 font-mono text-[11px]">
            <span className="text-confirmed">+{parsed.added}</span>
            <span className="text-refuted">−{parsed.removed}</span>
          </span>
        )}
        <span className="ml-auto flex items-center gap-3 self-center text-[12px] text-faint">
          {staged ? "staged" : "not staged"}
          {!staged && !file.conflict && <Quiet onClick={() => setDiscarding(true)}>Discard…</Quiet>}
          {file.unstaged !== "deleted" && file.staged !== "deleted" && (
            <OpenButton path={file.path} line={parsed && firstChange(parsed)} open={openFile} />
          )}
        </span>
      </header>
      {openFailed}
      {discarding && (
        <DiscardDialog project={project} files={[file]} onClose={() => setDiscarding(false)} onDiscarded={settle} />
      )}
      <ErrorNote error={move.error} />
      {file.conflict ? (
        <OutputText label={`Conflicts in ${file.path}`} text={diff.data.text} />
      ) : parsed?.lines.length ? (
          <DiffLines
            tall
            file={parsed}
            action={
              diff.data.hunks > 1
                ? {
                    label: staged ? "Unstage this part" : "Stage this part",
                    disabled: move.isPending,
                    onHunk: (n) => move.mutate(n),
                  }
                : undefined
            }
          />
      ) : (
        <Empty>
          {parsed?.status === "binary" ? "A binary file." : "No lines changed: an empty file, a rename, or its mode."}
        </Empty>
      )}
      {diff.data.truncated && <Empty>The diff is too long to show in full.</Empty>}
    </div>
  );
}

function CommitBox({
  project,
  status,
  files,
  drafts,
  onCommitted,
}: {
  project: Project;
  status: GitStatus;
  files: number;
  drafts: Map<string, string>;
  onCommitted: (c: Commit) => void;
}) {
  const client = useQueryClient();
  const [message, setMessage] = useState(drafts.get(project.root) ?? "");
  const [hooks, setHooks] = useState(true);
  const write = (text: string) => {
    if (text) drafts.set(project.root, text);
    else drafts.delete(project.root);
    setMessage(text);
  };
  const propose = useMutation({
    mutationFn: () => call("git.propose", { repo: project.root }),
    onMutate: () => message,
    onSuccess: (p) => write(p.message),
  });
  const commit = useMutation({
    mutationFn: () =>
      call("git.commit", {
        repo: project.root,
        message,
        staged: status.staged,
        hooks: hooks && status.commit_hooks.length > 0,
      }),
    onSuccess: (c) => {
      write("");
      onCommitted(c);
    },
    onSettled: () => client.invalidateQueries({ queryKey: keys.git(project.root) }),
  });
  const ready = message.trim() !== "" && status.has_identity && !commit.isPending;
  const long = message.split("\n")[0]!.length > 72;
  return (
    <section aria-label="Commit" className="rise flex shrink-0 flex-col gap-2.5 border-t border-line p-4">
      <textarea
        aria-label="Commit message"
        placeholder="What does this commit do?"
        rows={2}
        value={message}
        onChange={(e) => write(e.target.value)}
        onKeyDown={(e) => {
          if (e.metaKey && e.key === "Enter" && ready) commit.mutate();
        }}
        className="field field-sizing-content max-h-44 min-h-14 resize-none py-2 leading-relaxed"
      />
      <div className="flex items-baseline justify-between gap-3 text-[12px] text-faint">
        <span>
          {long
            ? "The first line is over 72 characters."
            : propose.data && propose.data.message === message
              ? `From ${propose.data.source}.`
              : ""}
        </span>
        <span className="flex gap-3">
          {propose.data?.message === message && propose.context?.trim() && propose.context !== message && (
            <Quiet onClick={() => write(propose.context!)}>Put mine back</Quiet>
          )}
          <Quiet disabled={propose.isPending} onClick={() => propose.mutate()}>
            Suggest a message
          </Quiet>
        </span>
      </div>
      <Button variant="primary" shortcut="⌘↵" disabled={!ready} onClick={() => commit.mutate()}>
        {commit.isPending ? "Committing…" : files ? `Commit ${counted(files, "file")}` : "Commit the merge"}
      </Button>
      {status.commit_hooks.length > 0 && (
        <Switch
          checked={hooks}
          onChange={setHooks}
          label={`Run the repository's hooks (${status.commit_hooks.join(", ")}). They run outside the check sandbox.`}
        />
      )}
      {!status.has_identity && (
        <Callout title="git does not know who you are">
          Set your name and email with <Mono>git config --global user.name</Mono> and{" "}
          <Mono>git config --global user.email</Mono>.
        </Callout>
      )}
      <ErrorNote error={commit.error ?? propose.error} />
    </section>
  );
}

function PushDialog({
  project,
  status,
  onClose,
  onPushed,
}: {
  project: Project;
  status: GitStatus;
  onClose: () => void;
  onPushed: (s: GitStatus) => void;
}) {
  // What the user confirms is what was on screen when the dialog opened, not what a later
  // refresh brought. Core refuses the push when the branch has moved.
  const [shown] = useState(status);
  const target = shown.push!;
  const [hooks, setHooks] = useState(true);
  const commits = useQuery({
    queryKey: [...keys.git(project.root), "outgoing", shown.head],
    queryFn: () => call("git.log", { repo: project.root, limit: Math.min(target.commits, 20) }),
  });
  const push = useMutation({
    mutationFn: () =>
      call("git.push", {
        repo: project.root,
        target,
        head: shown.head!,
        hooks: hooks && shown.push_hooks.length > 0,
      }),
    onSuccess: (s) => {
      onPushed(s);
      onClose();
    },
  });
  return (
    <Modal title="Push to the remote?" className="confirmation" onClose={onClose}>
      <div className="flex flex-col gap-4 overflow-auto px-6 pb-6 text-[13px]">
        <p>
          {counted(target.commits, "commit")} from <Mono>{shown.branch}</Mono> to{" "}
          <Mono>
            {target.remote}/{target.branch}
          </Mono>
          {!target.exists && ", a new branch"}.
        </p>
        <p className="selectable -mt-2 text-[12px] break-all text-faint">{tildify(target.url)}</p>
        {target.branch === shown.default_branch && (
          <Callout title={`${target.branch} is the default branch`}>
            The commits go straight to it, without a pull request.
          </Callout>
        )}
        <ul className="flex flex-col gap-1 text-[12.5px]">
          {commits.data?.map((c) => (
            <li key={c.sha} className="flex gap-2.5">
              <Mono className="shrink-0 text-faint">{c.sha.slice(0, 8)}</Mono>
              <span className="truncate">{c.subject}</span>
            </li>
          ))}
          {target.commits > 20 && <li className="text-faint">and {target.commits - 20} more</li>}
        </ul>
        {shown.push_hooks.length > 0 && (
          <Switch checked={hooks} onChange={setHooks} label="Run the repository's pre-push hook" />
        )}
        <ErrorNote error={push.error} />
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={push.isPending} onClick={() => push.mutate()}>
            {push.isPending ? "Pushing…" : `Push ${counted(target.commits, "commit")}`}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

/** Nothing to review here: what else in this project waits for the user. */
function Clean({ project, status, onOpenRun }: { project: Project; status: GitStatus; onOpenRun: (id: number) => void }) {
  const runs = useRuns(project.root);
  const waiting = (runs.data ?? []).filter((r) => actions(r).take && r.bundle?.changed_files.length);
  const worktrees = useQuery({
    queryKey: [...keys.git(project.root), "worktrees"],
    queryFn: () => call("git.worktrees", { repo: project.root }),
  });
  const others = (worktrees.data ?? []).filter((w) => w.run_id === null && w.path !== project.root);
  return (
    <div className="m-auto flex w-full max-w-xl flex-col gap-10 py-10">
      <div className="flex flex-col gap-2">
        <p className="display text-[28px]">{status.files.length ? "Nothing shown" : "Your checkout is clean"}</p>
        <p className="text-[13px] leading-relaxed text-muted">
          {waiting.length
            ? "Finished agent work waits in its own copy until you take it."
            : "Changes you make, or take from a run, appear here to review and commit."}
        </p>
      </div>
      {waiting.length > 0 && (
        <Trail className="-mx-4">
          {waiting.slice(0, 5).map((r) => (
            <button
              key={r.id}
              type="button"
              data-row
              onClick={() => onOpenRun(r.id)}
              className="grid w-full grid-cols-[12px_minmax(0,1fr)] gap-x-3 px-4 py-2.5 text-left"
            >
              <Mark tone={statusTone(r)} className="mt-1" />
              <span className="flex min-w-0 flex-col">
                <span className="truncate text-[13px] font-medium">{r.intent ?? `Run ${r.id}`}</span>
                <span className="text-[12px] text-faint">
                  {statusLabel(r)}, {counted(r.bundle!.changed_files.length, "file")}
                </span>
              </span>
            </button>
          ))}
        </Trail>
      )}
      {others.length > 0 && (
        <Clause title="Other worktrees">
          <ul className="flex flex-col gap-1.5 text-[12.5px]">
            {others.map((w) => (
              <li key={w.path} className="flex flex-wrap items-baseline gap-x-3">
                <span>{w.branch ?? "detached"}</span>
                <span className="selectable text-[12px] break-all text-faint">{tildify(w.path)}</span>
              </li>
            ))}
          </ul>
        </Clause>
      )}
    </div>
  );
}

const PAGE = 40;

function History({
  project,
  head,
  open,
  onOpen,
}: {
  project: Project;
  head: string | null;
  open: string | null;
  onOpen: (sha: string) => void;
}) {
  const [limit, setLimit] = useState(PAGE);
  const [menu, openMenu] = useMenu();
  const log = useQuery({
    queryKey: [...keys.git(project.root), "log", head, limit],
    queryFn: () => call("git.log", { repo: project.root, limit }),
    placeholderData: (before) => before,
  });
  return (
    <div className="min-h-0 flex-1 overflow-y-auto py-2">
      <div className="px-4 pt-2 empty:hidden">
        <ErrorNote error={log.error} />
        {log.isPending && <Inching label="Reading history…" />}
        {log.data?.length === 0 && <Empty>No commits yet.</Empty>}
      </div>
      <Trail follow>
        {log.data?.map((c) => (
          <button
            key={c.sha}
            type="button"
            data-row
            aria-current={open === c.sha ? "true" : undefined}
            onClick={() => onOpen(c.sha)}
            onContextMenu={(e) =>
              openMenu(e, [
                { label: "Copy commit hash", onSelect: () => void navigator.clipboard.writeText(c.sha) },
                { label: "Copy subject", onSelect: () => void navigator.clipboard.writeText(c.subject) },
              ])
            }
            className="flex w-full flex-col px-4 py-2 text-left"
          >
            <span className="w-full truncate text-[13px]">{c.subject}</span>
            <span className="flex w-full gap-3 text-[12px] text-faint">
              <span className="truncate">{c.author}</span>
              <span className="shrink-0">{ago(c.at, Date.now() / 1000)}</span>
              {c.on_remote === false && <span className="ml-auto shrink-0 text-running">not pushed</span>}
            </span>
          </button>
        ))}
      </Trail>
      {log.data?.length === limit && limit < 200 && (
        <div className="p-4">
          <Button onClick={() => setLimit(Math.min(200, limit + PAGE * 2))}>Show older commits</Button>
        </div>
      )}
      {menu}
    </div>
  );
}

function CommitDetail({ project, sha }: { project: Project; sha: string }) {
  const detail = useQuery({
    queryKey: ["commit", project.root, sha],
    queryFn: () => call("git.show", { repo: project.root, sha }),
    staleTime: Infinity,
  });
  if (detail.error) return <ErrorNote error={detail.error} />;
  if (!detail.data) return <Inching label="Reading the commit…" />;
  const { commit: c, body, text, truncated } = detail.data;
  return (
    <div className="flex min-w-0 flex-col gap-6">
      <header className="flex flex-col gap-2.5">
        <h2 className="display selectable text-[clamp(18px,2.6cqw,24px)]">{c.subject}</h2>
        <p className="flex flex-wrap gap-x-4 text-[12.5px] text-faint">
          <Mono className="selectable">{c.sha.slice(0, 8)}</Mono>
          <span>{c.author}</span>
          <span>{ago(c.at, Date.now() / 1000)}</span>
          {c.refs.length > 0 && <span>{c.refs.join(", ")}</span>}
        </p>
        {body && <p className="selectable max-w-[72ch] text-[13px] leading-relaxed whitespace-pre-wrap text-muted">{body}</p>}
      </header>
      <DiffView text={text} truncated={truncated} empty="This commit changes no files." />
    </div>
  );
}
