import { ArrowDown, ArrowUp, RefreshCw } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { call } from "../core/client";
import { parseDiff } from "../core/diff";
import { ago, counted, groups, tracking } from "../core/git";
import { tildify } from "../core/paths";
import type { ChangedFile, Commit, GitStatus, Project, RunView } from "../core/protocol";
import { actions, statusLabel } from "../core/runs";
import { Button, Callout, Clause, Empty, ErrorNote, Mono, Segmented, Switch } from "../ui/kit";
import { Modal } from "../ui/Modal";
import { OutputText } from "../ui/Output";
import { BranchMenu } from "./BranchMenu";
import { keys, useGitStatus, useRuns } from "./core";
import { DiffLines, DiffView } from "./DiffView";

/** The user's checkout: review what changed, commit it, and push it. */
export function ChangesView({
  project,
  drafts,
  onOpenRun,
}: {
  project: Project;
  /** Unfinished commit messages by project, kept while the window is open. */
  drafts: Map<string, string>;
  onOpenRun: (id: number) => void;
}) {
  const client = useQueryClient();
  const status = useGitStatus(project.root);
  const [tab, setTab] = useState<"changes" | "history">("changes");
  const [pushing, setPushing] = useState(false);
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

  return (
    <div className="document rise min-w-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex flex-col gap-7 pb-20">
        <header className="flex flex-col gap-4">
          <h1 className="display text-[30px]">Changes</h1>
          {s && (
            <div className="flex flex-wrap items-center gap-2">
              <BranchMenu project={project} status={s} onChanged={settle} />
              <span className="mr-auto px-1 text-[12.5px] text-muted">{tracking(s)}</span>
              {s.push && (
                <Button disabled={sync.isPending} onClick={() => sync.mutate("git.fetch")}>
                  <RefreshCw size={13} className={sync.variables === "git.fetch" && sync.isPending ? "animate-spin" : ""} />
                  Fetch
                </Button>
              )}
              {s.behind > 0 && (
                <Button disabled={sync.isPending} onClick={() => sync.mutate("git.pull")}>
                  <ArrowDown size={13} /> Pull {s.behind}
                </Button>
              )}
              {s.push && s.push.commits > 0 && (
                <Button onClick={() => setPushing(true)}>
                  <ArrowUp size={13} /> Push {s.push.commits}
                </Button>
              )}
            </div>
          )}
          <ErrorNote error={sync.error} />
        </header>
        {status.isError && !s ? (
          <div>
            <ErrorNote error={status.error} />
            <Button className="mt-3" onClick={() => void status.refetch()}>
              Retry reading changes
            </Button>
          </div>
        ) : !s ? (
          <p role="status" className="text-muted">
            Reading changes…
          </p>
        ) : (
          <>
            <div className="flex">
              <Segmented
                label="Section"
                value={tab}
                options={[
                  { value: "changes", label: s.files.length ? `Changes · ${s.files.length}` : "Changes" },
                  { value: "history", label: "History" },
                ]}
                onChange={setTab}
              />
            </div>
            {tab === "changes" ? (
              <Changes
                project={project}
                status={s}
                drafts={drafts}
                settle={settle}
                onPush={() => setPushing(true)}
                onOpenRun={onOpenRun}
              />
            ) : (
              <History project={project} head={s.head} />
            )}
          </>
        )}
        {pushing && s && (
          <PushDialog project={project} status={s} onClose={() => setPushing(false)} onPushed={settle} />
        )}
      </div>
    </div>
  );
}

function Changes({
  project,
  status,
  drafts,
  settle,
  onPush,
  onOpenRun,
}: {
  project: Project;
  status: GitStatus;
  drafts: Map<string, string>;
  settle: (s: GitStatus) => void;
  onPush: () => void;
  onOpenRun: (id: number) => void;
}) {
  const { conflicts, staged, unstaged } = groups(status.files);
  const [committed, setCommitted] = useState<Commit | null>(null);
  const move = useMutation({
    mutationFn: ({ how, paths }: { how: "git.stage" | "git.unstage"; paths: string[] }) =>
      call(how, { repo: project.root, paths }),
    onSuccess: settle,
  });
  const all = (how: "git.stage" | "git.unstage", files: ChangedFile[]) =>
    move.mutate({ how, paths: files.filter((f) => !f.secret).map((f) => f.path) });
  const list = (files: ChangedFile[], isStaged: boolean) => (
    <ul className="flex flex-col">
      {files.map((f) => (
        <FileRow
          key={f.path}
          project={project}
          file={f}
          staged={isStaged}
          busy={move.isPending}
          onMove={() => move.mutate({ how: isStaged ? "git.unstage" : "git.stage", paths: [f.path] })}
          settle={settle}
        />
      ))}
    </ul>
  );

  return (
    <>
      <Waiting project={project} onOpenRun={onOpenRun} />
      {status.operation && (
        <Callout title={`A ${status.operation} is in progress`}>
          {conflicts.length
            ? "Resolve the conflicts in your editor, then stage the files."
            : status.operation === "merge"
              ? "Commit to finish it."
              : `Finish it in a terminal with git ${status.operation} --continue.`}
        </Callout>
      )}
      <ErrorNote error={move.error} />
      {committed && staged.length === 0 && (
        <Callout
          tone="confirmed"
          title={`Committed ${committed.sha.slice(0, 8)}: ${committed.subject}`}
          actions={
            status.push &&
            status.push.commits > 0 && <Button onClick={onPush}>Push {counted(status.push.commits, "commit")}</Button>
          }
        />
      )}
      {status.files.length === 0 && !status.operation && (
        <Empty>Nothing to commit. Edits in this repository appear here.</Empty>
      )}
      {conflicts.length > 0 && <Clause title="Conflicts">{list(conflicts, false)}</Clause>}
      {unstaged.length > 0 && (
        <Clause
          title={`Not staged · ${unstaged.length}`}
          aside={
            <Quiet disabled={move.isPending} onClick={() => all("git.stage", unstaged)}>
              Stage all
            </Quiet>
          }
        >
          {list(unstaged, false)}
        </Clause>
      )}
      {staged.length > 0 && (
        <Clause
          title={`Staged · ${staged.length}`}
          aside={
            <Quiet disabled={move.isPending} onClick={() => all("git.unstage", staged)}>
              Unstage all
            </Quiet>
          }
        >
          {list(staged, true)}
        </Clause>
      )}
      {status.truncated && <Empty>Only the first {status.files.length} changed files are listed.</Empty>}
      {(staged.length > 0 || (status.operation === "merge" && !conflicts.length)) && (
        <CommitBox
          project={project}
          status={status}
          files={staged.length}
          drafts={drafts}
          onCommitted={setCommitted}
        />
      )}
      <OtherWorktrees project={project} />
    </>
  );
}

const STATE = {
  added: "added",
  modified: "",
  deleted: "deleted",
  renamed: "renamed",
  typechange: "type changed",
} as const;

function FileRow({
  project,
  file,
  staged,
  busy,
  onMove,
  settle,
}: {
  project: Project;
  file: ChangedFile;
  staged: boolean;
  busy: boolean;
  onMove: () => void;
  settle: (s: GitStatus) => void;
}) {
  const [open, setOpen] = useState(false);
  const cut = file.path.lastIndexOf("/") + 1;
  const state = file.conflict ? "both changed" : STATE[(staged ? file.staged : file.unstaged) ?? "modified"];
  return (
    <li className="border-t border-line first:border-t-0">
      <div className="flex items-center gap-3">
        <button
          type="button"
          aria-expanded={open}
          disabled={file.secret}
          title={file.old_path ? `${file.old_path} → ${file.path}` : file.path}
          onClick={() => setOpen(!open)}
          className="flex min-w-0 flex-1 items-center gap-2.5 py-2 text-left text-[12.5px]"
        >
          <svg
            viewBox="0 0 16 16"
            className={`size-3 shrink-0 text-faint transition-transform ${open ? "rotate-90" : ""} ${file.secret ? "invisible" : ""}`}
            aria-hidden
          >
            <path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" />
          </svg>
          <span className="truncate">
            <span className="text-faint">{file.path.slice(0, cut)}</span>
            {file.path.slice(cut)}
          </span>
          {state && <span className="shrink-0 text-[11.5px] text-faint">{state}</span>}
          {file.secret && (
            <span className="shrink-0 text-[11.5px] text-faint">may hold secrets, not shown</span>
          )}
        </button>
        {(!file.secret || staged) && (
          <Quiet disabled={busy} onClick={onMove} label={`${staged ? "Unstage" : "Stage"} ${file.path}`}>
            {staged ? "Unstage" : file.conflict ? "Mark resolved" : "Stage"}
          </Quiet>
        )}
      </div>
      {open && <FileDiff project={project} file={file} staged={staged} settle={settle} />}
    </li>
  );
}

function FileDiff({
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
  const parsed = useMemo(() => parseDiff(diff.data?.text ?? "")[0], [diff.data?.text]);
  if (diff.error && !diff.data) return <ErrorNote error={diff.error} />;
  if (!diff.data)
    return (
      <p role="status" className="pb-3 text-faint">
        Reading the diff…
      </p>
    );
  return (
    <div className="mb-3 flex flex-col gap-2">
      <ErrorNote error={move.error} />
      {file.conflict ? (
        <OutputText label={`Conflicts in ${file.path}`} text={diff.data.text} />
      ) : parsed?.lines.length ? (
        <div className="overflow-hidden rounded-[8px] border border-line bg-raised">
          <DiffLines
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
        </div>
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
    drafts.set(project.root, text);
    setMessage(text);
  };
  const propose = useMutation({
    mutationFn: () => call("git.propose", { repo: project.root }),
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
    <section aria-label="Commit" className="flex flex-col gap-3">
      <div className="editor overflow-hidden rounded-[12px] border border-line-strong bg-raised">
        <textarea
          aria-label="Commit message"
          placeholder="What does this commit do?"
          rows={3}
          value={message}
          onChange={(e) => write(e.target.value)}
          onKeyDown={(e) => {
            if (e.metaKey && e.key === "Enter" && ready) commit.mutate();
          }}
          className="block w-full resize-y bg-transparent text-[13.5px] leading-relaxed"
        />
        <div className="flex flex-wrap items-center gap-2 px-3 pb-3">
          <Button variant="ghost" disabled={propose.isPending} onClick={() => propose.mutate()}>
            Suggest a message
          </Button>
          <span className="text-[12px] text-faint">
            {long
              ? "The first line is over 72 characters."
              : propose.data && propose.data.message === message
                ? `From ${propose.data.source}.`
                : ""}
          </span>
          <Button
            variant="primary"
            className="ml-auto"
            shortcut="⌘↵"
            disabled={!ready}
            onClick={() => commit.mutate()}
          >
            {commit.isPending ? "Committing…" : files ? `Commit ${counted(files, "file")}` : "Commit the merge"}
          </Button>
        </div>
      </div>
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
      <div className="flex flex-col gap-4 overflow-auto p-5 text-[13px]">
        <p>
          {counted(target.commits, "commit")} from <Mono>{shown.branch}</Mono> to{" "}
          <Mono>
            {target.remote}/{target.branch}
          </Mono>
          {!target.exists && ", a new branch"}.
        </p>
        <p className="selectable -mt-2 font-mono text-[11.5px] break-all text-faint">{tildify(target.url)}</p>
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
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={push.isPending} onClick={() => push.mutate()}>
            {push.isPending ? "Pushing…" : `Push ${counted(target.commits, "commit")}`}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

/** Finished runs whose change is still in its own worktree. */
function Waiting({ project, onOpenRun }: { project: Project; onOpenRun: (id: number) => void }) {
  const runs = useRuns(project.root);
  const waiting = (runs.data ?? []).filter((r: RunView) => actions(r).take && r.bundle?.changed_files.length);
  if (!waiting.length) return null;
  return (
    <Clause title="Agent work not taken yet">
      <ul className="flex flex-col gap-1">
        {waiting.slice(0, 5).map((r) => (
          <li key={r.id}>
            <button
              type="button"
              onClick={() => onOpenRun(r.id)}
              className="flex w-full items-baseline gap-3 py-1 text-left text-[12.5px] hover:underline"
            >
              <span className="truncate">{r.intent ?? `Run ${r.id}`}</span>
              <span className="ml-auto shrink-0 text-[11.5px] text-faint">
                {statusLabel(r).toLowerCase()}, {counted(r.bundle!.changed_files.length, "file")}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Clause>
  );
}

/** Checkouts of this repository that JAMNIK did not make. */
function OtherWorktrees({ project }: { project: Project }) {
  const list = useQuery({
    queryKey: [...keys.git(project.root), "worktrees"],
    queryFn: () => call("git.worktrees", { repo: project.root }),
  });
  const others = (list.data ?? []).filter((w) => w.run_id === null && w.path !== project.root);
  if (!others.length) return null;
  return (
    <Clause title="Other worktrees">
      <ul className="flex flex-col gap-1.5 text-[12.5px]">
        {others.map((w) => (
          <li key={w.path} className="flex flex-wrap items-baseline gap-x-3">
            <span>{w.branch ?? "detached"}</span>
            <span className="selectable font-mono text-[11.5px] break-all text-faint">{tildify(w.path)}</span>
          </li>
        ))}
      </ul>
    </Clause>
  );
}

const PAGE = 40;

function History({ project, head }: { project: Project; head: string | null }) {
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState<string | null>(null);
  const log = useQuery({
    queryKey: [...keys.git(project.root), "log", head, limit],
    queryFn: () => call("git.log", { repo: project.root, limit }),
    placeholderData: (before) => before,
  });
  if (log.error) return <ErrorNote error={log.error} />;
  if (!log.data) return <Empty>Reading history…</Empty>;
  if (!log.data.length) return <Empty>No commits yet.</Empty>;
  return (
    <div className="flex flex-col gap-4">
      <ul className="flex flex-col">
        {log.data.map((c) => (
          <li key={c.sha} className="border-t border-line first:border-t-0">
            <button
              type="button"
              aria-expanded={open === c.sha}
              onClick={() => setOpen(open === c.sha ? null : c.sha)}
              className="flex w-full flex-col gap-0.5 py-2.5 text-left"
            >
              <span className="text-[13px]">{c.subject}</span>
              <span className="flex flex-wrap gap-x-3 text-[11.5px] text-faint">
                <Mono>{c.sha.slice(0, 8)}</Mono>
                <span>{c.author}</span>
                <span>{ago(c.at, Date.now() / 1000)}</span>
                {c.refs.length > 0 && <span>{c.refs.join(", ")}</span>}
                {c.on_remote === false && <span className="text-running">not pushed</span>}
              </span>
            </button>
            {open === c.sha && <CommitDiff project={project} sha={c.sha} />}
          </li>
        ))}
      </ul>
      {log.data.length === limit && limit < 200 && (
        <Button className="self-start" onClick={() => setLimit(Math.min(200, limit + PAGE * 2))}>
          Show older commits
        </Button>
      )}
    </div>
  );
}

function CommitDiff({ project, sha }: { project: Project; sha: string }) {
  const detail = useQuery({
    queryKey: ["commit", project.root, sha],
    queryFn: () => call("git.show", { repo: project.root, sha }),
    staleTime: Infinity,
  });
  if (detail.error) return <ErrorNote error={detail.error} />;
  if (!detail.data) return <Empty>Reading the commit…</Empty>;
  return (
    <div className="flex flex-col gap-3 pb-4">
      {detail.data.body && (
        <p className="selectable text-[12.5px] leading-relaxed whitespace-pre-wrap text-muted">{detail.data.body}</p>
      )}
      <DiffView text={detail.data.text} truncated={detail.data.truncated} empty="This commit changes no files." />
    </div>
  );
}

function Quiet({
  children,
  label,
  ...props
}: {
  children: string;
  label?: string;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      className="shrink-0 rounded-[6px] px-2 py-1 font-sans text-[12px] text-muted hover:bg-sunken hover:text-ink disabled:opacity-50"
      {...props}
    >
      {children}
    </button>
  );
}
