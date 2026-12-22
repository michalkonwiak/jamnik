import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { call } from "../core/client";
import { ago, counted } from "../core/git";
import { choiceLabel } from "../core/models";
import type { ForgeState, Project, Pull, PullEvidence, PullsParams, Review, Thread } from "../core/protocol";
import { checkTask, READY_TONE, standing, threadTask } from "../core/pulls";
import { Button, Callout, Clause, Empty, ErrorNote, Glyph, Inching, Mark, Mono, Quiet, Segmented, Status, Switch } from "../ui/kit";
import { CopyButton } from "../ui/CopyButton";
import { useMenu } from "../ui/Menu";
import { carry } from "../ui/motion";
import { Trail } from "../ui/Stretch";
import { keys, useModelSettings } from "./core";
import { DiffView } from "./DiffView";
import { BackTo, Split } from "./layout";
import { useMotionPreference } from "./preferences";
import { ReportView } from "./ReportView";

type Filter = NonNullable<PullsParams["state"]>;
const since = (iso: string) => ago(Date.parse(iso) / 1000, Date.now() / 1000);

interface Actions {
  onTask: (text: string) => void;
  onChanges: () => void;
}

/** Pull requests of this repository, through the CLI of the service that hosts it. */
export function PullsView({ project, ...actions }: { project: Project } & Actions) {
  const [open, setOpen] = useState<number | "new" | null>(null);
  const state = useQuery({
    queryKey: [...keys.pulls(project.root), "state"],
    queryFn: () => call("pulls.state", { repo: project.root }),
    staleTime: 60_000,
  });
  if (!state.data?.ready)
    return (
      <div className="document min-w-0 flex-1 overflow-y-auto">
        <div className="sheet flex min-h-full flex-col justify-center">
          <h1 className="sr-only">Pull requests</h1>
          {state.isPending ? (
            <Inching label="Asking the hosting service…" />
          ) : state.data ? (
            <Unavailable state={state.data} onRetry={() => void state.refetch()} busy={state.isFetching} />
          ) : (
            <ErrorNote error={state.error} />
          )}
        </div>
      </div>
    );
  const repo = state.data.repo!;
  return (
    <>
      <h1 className="sr-only">Pull requests</h1>
      <Split
        chosen={open !== null}
        list={<PullList project={project} repo={repo} open={open} onOpen={setOpen} />}
        detail={
          <div className="sheet flex min-h-full flex-col gap-7">
            <BackTo label="Pull requests" onClick={() => setOpen(null)} />
            {open === "new" ? (
              <NewPull project={project} repo={repo} onDone={setOpen} onChanges={actions.onChanges} />
            ) : open !== null ? (
              <PullPage key={open} project={project} number={open} {...actions} />
            ) : (
              <div className="m-auto">
                <Empty>Choose a pull request, or open one from this branch.</Empty>
              </div>
            )}
          </div>
        }
      />
    </>
  );
}

function Unavailable({ state, onRetry, busy }: { state: ForgeState; onRetry: () => void; busy: boolean }) {
  return (
    <div className="flex max-w-xl flex-col items-start gap-4 text-[13.5px] leading-relaxed text-muted">
      <p className="display text-[28px] text-ink">{state.reason}</p>
      {state.fix && (
        <>
          <p>
            JAMNIK works through the GitHub CLI, which keeps your sign-in. Run this in a terminal, then check again.
          </p>
          <div className="flex max-w-full items-center gap-2 bg-ink/6 py-1 pr-1 pl-4">
            <Mono className="selectable min-w-0 truncate text-ink">{state.fix}</Mono>
            <CopyButton text={state.fix} label="Copy" />
          </div>
        </>
      )}
      <Button variant="primary" disabled={busy} onClick={onRetry}>
        {busy ? "Checking…" : "Check again"}
      </Button>
    </div>
  );
}

function PullList({
  project,
  repo,
  open,
  onOpen,
}: {
  project: Project;
  repo: string;
  open: number | "new" | null;
  onOpen: (n: number | "new") => void;
}) {
  const still = useMotionPreference();
  const [menu, openMenu] = useMenu();
  const [filter, setFilter] = useState<Filter>("open");
  const list = useQuery({
    queryKey: [...keys.pulls(project.root), "list", filter],
    queryFn: () => call("pulls.list", { repo: project.root, state: filter }),
    staleTime: 30_000,
  });
  return (
    <>
      <header className="flex shrink-0 flex-col gap-3 px-4 pt-3">
        <div className="flex items-baseline justify-between gap-3">
          <p className="flex h-8 min-w-0 items-center truncate text-[14px] font-semibold">{repo}</p>
          <Quiet disabled={list.isFetching} onClick={() => void list.refetch()}>
            {list.isFetching ? "Loading…" : "Refresh"}
          </Quiet>
        </div>
        <Button className="self-start" onClick={() => onOpen("new")}>
          <Glyph name="plus" /> New pull request
        </Button>
        <Segmented
          look="tabs"
          label="State"
          value={filter}
          options={[
            { value: "open", label: "Open" },
            { value: "merged", label: "Merged" },
            { value: "closed", label: "Closed" },
          ]}
          onChange={setFilter}
        />
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto py-2">
        <div className="px-4 pt-2 empty:hidden">
          <ErrorNote error={list.error} />
          {list.isPending && <Inching label="Loading pull requests…" />}
          {list.data?.length === 0 && <Empty>No {filter} pull requests.</Empty>}
        </div>
        <Trail>
          {list.data?.map((p) => {
            const s = standing(p);
            return (
              <button
                key={p.number}
                type="button"
                data-row
                aria-current={open === p.number ? "true" : undefined}
                onClick={(e) =>
                  carry(e.currentTarget.querySelector<HTMLElement>("[data-title]"), still, () => onOpen(p.number))
                }
                onContextMenu={(e) =>
                  openMenu(e, [
                    { label: "Open", onSelect: () => onOpen(p.number) },
                    {
                      label: "Open on GitHub",
                      onSelect: () => void call("pulls.open", { repo: project.root, number: p.number }),
                    },
                    { label: "Copy branch name", onSelect: () => void navigator.clipboard.writeText(p.head) },
                  ])
                }
                className="grid w-full grid-cols-[12px_minmax(0,1fr)] gap-x-3 px-4 py-2.5 text-left"
              >
                <Mark tone={s.tone} className="mt-1" />
                <span className="flex min-w-0 flex-col">
                  <span data-title className="w-fit max-w-full truncate text-[13px] font-medium">
                    {p.title}
                  </span>
                  <span className="flex gap-3 text-[12px] text-faint">
                    <span className="text-muted">{s.text}</span>
                    <span >#{p.number}</span>
                    <span className="truncate">{p.author}</span>
                    <span className="ml-auto shrink-0">{since(p.updated_at)}</span>
                  </span>
                </span>
              </button>
            );
          })}
        </Trail>
      </div>
      {menu}
    </>
  );
}

function NewPull({
  project,
  repo,
  onDone,
  onChanges,
}: {
  project: Project;
  repo: string;
  onDone: (n: number | null) => void;
  onChanges: () => void;
}) {
  const client = useQueryClient();
  // Only what the user changed; the rest follows the proposal, which follows the base branch.
  const [edited, setEdited] = useState<{ title?: string; body?: string; base?: string }>({});
  const [base, setBase] = useState<string | null>(null);
  const [draft, setDraft] = useState(false);
  const proposal = useQuery({
    queryKey: [...keys.git(project.root), "proposal", base],
    queryFn: () => call("pulls.propose", { repo: project.root, base }),
    placeholderData: (before) => before,
    refetchOnMount: "always",
  });
  const p = proposal.data;
  const title = edited.title ?? p?.title ?? "";
  const body = edited.body ?? p?.body ?? "";
  const create = useMutation({
    mutationFn: () =>
      call("pulls.create", { repo: project.root, pull: { title, body, base: p!.base, head: p!.head, draft } }),
    onSuccess: ({ number }) => {
      void client.invalidateQueries({ queryKey: keys.pulls(project.root) });
      onDone(number);
    },
  });
  return (
    <>
      <h2 className="display text-[28px]">New pull request</h2>
      <ErrorNote error={proposal.error} />
      {proposal.isPending && <Inching label="Reading the branch…" />}
      {p && (
        <form
          className="flex flex-col gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            <Mono>{p.head}</Mono>
            <span className="text-faint">into</span>
            <input
              aria-label="Base branch"
              className="field h-8 w-44 font-mono text-[11.5px]"
              value={edited.base ?? p.base}
              onChange={(e) => setEdited({ ...edited, base: e.target.value })}
              onBlur={() => edited.base?.trim() && setBase(edited.base.trim())}
            />
          </div>
          {p.blocked && (
            <Callout title={p.blocked} actions={<Button onClick={onChanges}>Open Changes</Button>} />
          )}
          <label className="flex flex-col gap-1.5">
            <span className="text-[12px] text-faint">Title</span>
            <input
              className="field h-10 !text-[15px] font-medium"
              value={title}
              maxLength={256}
              onChange={(e) => setEdited({ ...edited, title: e.target.value })}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="text-[12px] text-faint">Description</span>
            <textarea
              className="field resize-y py-2.5 leading-relaxed select-text"
              rows={14}
              value={body}
              onChange={(e) => setEdited({ ...edited, body: e.target.value })}
            />
          </label>
          {p.evidence && (
            <p className="text-[12px] leading-relaxed text-faint">
              The verification part comes from run #{p.evidence.run_id}. It holds verdicts and test names, no
              logs. Remove anything you do not want to publish.
            </p>
          )}
          <Switch checked={draft} onChange={setDraft} label="Create it as a draft" />
          <ErrorNote error={create.error} />
          <div className="flex flex-wrap items-center justify-end gap-3">
            <span className="text-[12px] text-faint">Publishes this title and description to {repo}.</span>
            <Button
              type="submit"
              variant="primary"
              size="lg"
              disabled={
                p.blocked !== null ||
                !title.trim() ||
                create.isPending ||
                proposal.isFetching ||
                (edited.base !== undefined && edited.base.trim() !== p.base)
              }
            >
              {create.isPending ? "Creating…" : "Create on GitHub"}
            </Button>
          </div>
        </form>
      )}
    </>
  );
}

type Tab = "conversation" | "changes" | "checks" | "evidence";

function PullPage({
  project,
  number,
  onTask,
}: { project: Project; number: number } & Actions) {
  const client = useQueryClient();
  const [tab, setTab] = useState<Tab>("conversation");
  const [comment, setComment] = useState("");
  const at = { repo: project.root, number };
  const pull = useQuery({
    queryKey: [...keys.pulls(project.root), "pull", number],
    queryFn: () => call("pulls.show", at),
    // CI moves while the page is open.
    refetchInterval: (q) => (q.state.data?.pending ? 20_000 : false),
  });
  const refresh = () => client.invalidateQueries({ queryKey: keys.pulls(project.root) });
  const post = useMutation({
    mutationFn: (p: { body: string; reply_to?: number }) => call("pulls.comment", { ...at, ...p }),
    onSuccess: refresh,
  });
  const web = useMutation({ mutationFn: () => call("pulls.open", at) });
  // The agent starts from the checkout's commit, so the checkout has to be on this branch.
  const fix = useMutation({
    mutationFn: async (text: string) => {
      const now = await call("git.status", { repo: project.root });
      if (now.branch !== pull.data!.head) {
        await call("git.fetch", { repo: project.root });
        await call("git.switch", { repo: project.root, branch: pull.data!.head });
        void client.invalidateQueries({ queryKey: keys.projects });
        void client.invalidateQueries({ queryKey: keys.git(project.root) });
      }
      return text;
    },
    onSuccess: (text) => onTask(text),
  });
  const p = pull.data;
  if (!p)
    return pull.error ? <ErrorNote error={pull.error} /> : <Inching label={`Loading pull request #${number}…`} />;
  const s = standing(p);
  const fixable = p.state === "open" && !p.fork;
  const fixButton = (text: string) =>
    fixable && (
      <Button
        disabled={fix.isPending}
        title={`Switches to ${p.head} and prepares a task you can edit`}
        onClick={() => fix.mutate(text)}
      >
        Prepare a fix
      </Button>
    );
  return (
    <>
      <header className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] text-faint">
          <Status tone={s.tone}>
            <span className="first-letter:uppercase">{s.text}</span>
          </Status>
          <span>
            #{p.number} by {p.author}
          </span>
          <span>
            {counted(p.files, "file")}, <span className="text-confirmed">+{p.additions}</span>{" "}
            <span className="text-refuted">−{p.deletions}</span>
          </span>
        </div>
        <h2 data-carried className="display selectable w-fit text-[clamp(21px,3.8cqw,32px)]">
          {p.title}
        </h2>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Mono className="selectable break-all text-muted">
            {p.head} → {p.base}
          </Mono>
          <Button variant={p.ready ? "primary" : "secondary"} disabled={web.isPending} onClick={() => web.mutate()}>
            {p.ready ? "Merge on GitHub" : "Open on GitHub"} <Glyph name="out" size={8} />
          </Button>
        </div>
        <ErrorNote error={web.error ?? fix.error} />
      </header>
      {p.readiness.length > 0 && (
        <section aria-label="Merge readiness" className="flex flex-col gap-2">
          <h3 className="text-[14px] font-semibold">{p.ready ? "Ready to merge" : "Not ready to merge"}</h3>
          <ul className="flex flex-col gap-1.5 text-[12.5px]">
            {p.readiness.map((i) => (
              <li key={i.text} className="flex items-center gap-3">
                <Mark tone={READY_TONE[i.state]} />
                <span className={i.state === "ok" ? "text-muted" : ""}>{i.text}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="flex">
        <Segmented
          look="tabs"
          label="Section"
          value={tab}
          options={[
            { value: "conversation", label: "Conversation" },
            { value: "changes", label: "Changes" },
            { value: "checks", label: "CI", count: p.checks.length },
            { value: "evidence", label: "Evidence" },
          ]}
          onChange={setTab}
        />
      </div>
      {tab === "conversation" && (
        <div className="flex flex-col gap-6">
          {p.body.trim() ? <Prose text={p.body} /> : <Empty>No description.</Empty>}
          {p.reviews.map((r, i) => (
            <Said key={`r${i}`} author={r.author} what={r.state} at={r.at} body={r.body} />
          ))}
          {p.comments.map((c, i) => (
            <Said key={`c${i}`} author={c.author} at={c.at} body={c.body} />
          ))}
          {p.threads.map((t, i) => (
            <ThreadBox
              key={t.comments[0]?.id ?? i}
              thread={t}
              canReply={p.state === "open"}
              action={!t.resolved && fixButton(threadTask(p, t))}
              onReply={(body) => post.mutateAsync({ body, reply_to: t.comments[0]!.id })}
            />
          ))}
          <Clause title="Comment">
            <Answer
              label="Comment"
              text={comment}
              onText={setComment}
              onSend={() => post.mutateAsync({ body: comment })}
            />
          </Clause>
        </div>
      )}
      {tab === "changes" && <PullDiff project={project} pull={p} />}
      {tab === "checks" && (
        <ul className="flex flex-col">
          {p.checks.length === 0 && <Empty>No CI checks reported.</Empty>}
          {p.checks.map((c, i) => (
            <li
              key={`${c.name}${i}`}
              className="flex min-h-10 items-center gap-3 text-[13px]"
            >
              <Mark tone={{ passed: "confirmed", failed: "refuted", pending: "running", skipped: "neutral" }[c.state] as "confirmed"} />
              <span className="min-w-0 truncate">{c.name}</span>
              <span className="ml-auto text-[12px] text-faint">{c.state}</span>
              {c.state === "failed" && fixButton(checkTask(p, c.name))}
            </li>
          ))}
        </ul>
      )}
      {tab === "evidence" && (
        <div className="flex flex-col gap-9">
          <AgentReview
            project={project}
            pull={p}
            onQuote={(text) => {
              setComment((old) => (old ? `${old}\n\n${text}` : text));
              setTab("conversation");
            }}
          />
          <Evidence evidence={p.evidence} />
        </div>
      )}
    </>
  );
}

function PullDiff({ project, pull }: { project: Project; pull: Pull }) {
  const diff = useQuery({
    queryKey: [...keys.pulls(project.root), "diff", pull.number, pull.head_sha],
    queryFn: () => call("pulls.diff", { repo: project.root, number: pull.number }),
    staleTime: Infinity,
  });
  if (diff.error) return <ErrorNote error={diff.error} />;
  if (!diff.data) return <Inching label="Loading the diff…" />;
  return (
    <DiffView text={diff.data.text} truncated={diff.data.truncated} empty="This pull request changes no files." />
  );
}

function Evidence({ evidence }: { evidence: PullEvidence | null }) {
  if (!evidence)
    return (
      <Clause title="JAMNIK's verification">
        <Empty>
          No run you took on this Mac matches this branch, so JAMNIK has verified nothing here. CI is the only
          evidence.
        </Empty>
      </Clause>
    );
  return (
    <Clause title="JAMNIK's verification" aside={`run #${evidence.run_id}`}>
      {!evidence.exact && (
        <Callout title="The branch differs from what was verified">
          These verdicts are about the agent's change. Commits or edits after it were not checked here.
        </Callout>
      )}
      <ReportView report={evidence.report} preexisting={[]} />
    </Clause>
  );
}

/** A model's reading of the pull request. It costs one call, and stays on this Mac. */
function AgentReview({
  project,
  pull,
  onQuote,
}: {
  project: Project;
  pull: Pull;
  onQuote: (text: string) => void;
}) {
  const client = useQueryClient();
  const settings = useModelSettings(project.root);
  const key = ["pull-review", project.root, pull.number, pull.head_sha];
  const found = useQuery<Review | null>({ queryKey: key, queryFn: () => null, enabled: false });
  const review = useMutation({
    mutationFn: () => call("pulls.review", { repo: project.root, number: pull.number }),
    onSuccess: (r) => client.setQueryData(key, r),
    onSettled: () => client.invalidateQueries({ queryKey: keys.usage }),
  });
  const choice = settings.data?.review.choice;
  return (
    <Clause title="Model review">
      <p className="text-[12.5px] leading-relaxed text-muted">
        One call to {choice ? choiceLabel(choice) : "the review model"}. It reads the description, this
        repository's rules, and the diff. Findings are an opinion, not a check, and are not posted.
      </p>
      <Button
        className="self-start"
        disabled={review.isPending || !choice}
        onClick={() => review.mutate()}
      >
        {review.isPending ? "Reviewing…" : found.data ? "Review again" : "Review this pull request"}
      </Button>
      <ErrorNote error={review.error} />
      {found.data && found.data.findings.length === 0 && <Empty>The model found nothing to raise.</Empty>}
      <ul className="flex flex-col">
        {found.data?.findings.map((f, i) => (
          <li key={i} className="flex items-start gap-4 py-2.5 text-[13.5px]">
            <span className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="selectable">{f.problem}</span>
              <Mono className="break-all text-faint">{f.file}</Mono>
            </span>
            <Button variant="ghost" onClick={() => onQuote(`\`${f.file}\`: ${f.problem}`)}>
              Add to comment
            </Button>
          </li>
        ))}
      </ul>
    </Clause>
  );
}

function ThreadBox({
  thread,
  canReply,
  action,
  onReply,
}: {
  thread: Thread;
  canReply: boolean;
  action: ReactNode;
  onReply: (body: string) => Promise<unknown>;
}) {
  const [open, setOpen] = useState(!thread.resolved);
  const [text, setText] = useState("");
  const state = [thread.resolved && "resolved", thread.outdated && "outdated"].filter(Boolean).join(", ");
  return (
    <section aria-label={`Conversation on ${thread.path}`} className="flex flex-col gap-3 bg-ink/4 p-4">
      <header className="flex items-center gap-3">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="min-w-0 truncate text-left font-mono text-[11.5px] hover:underline"
        >
          {thread.path}
          {thread.line ? `:${thread.line}` : ""}
        </button>
        {state && <span className="text-[12px] text-faint">{state}</span>}
        <span className="ml-auto">{action}</span>
      </header>
      {open && (
        <>
          {thread.comments.map((c) => (
            <Said key={c.id} author={c.author} at={c.at} body={c.body} />
          ))}
          {canReply && (thread.comments[0]?.id ?? 0) > 0 && (
            <Answer label="Reply" text={text} onText={setText} onSend={() => onReply(text)} />
          )}
        </>
      )}
    </section>
  );
}

/** A text the user publishes by pressing the button, and nothing else. */
function Answer({
  label,
  text,
  onText,
  onSend,
}: {
  label: string;
  text: string;
  onText: (t: string) => void;
  onSend: () => Promise<unknown>;
}) {
  const send = useMutation({ mutationFn: onSend, onSuccess: () => onText("") });
  return (
    <div className="flex flex-col gap-2">
      <textarea
        aria-label={label}
        placeholder={label === "Reply" ? "Reply…" : "Write a comment…"}
        rows={text ? 4 : 1}
        className="field resize-y py-2 leading-relaxed"
        value={text}
        onChange={(e) => onText(e.target.value)}
      />
      {text.trim() && (
        <Button className="self-end" disabled={send.isPending} onClick={() => send.mutate()}>
          {send.isPending ? "Posting…" : `Post ${label.toLowerCase()} to GitHub`}
        </Button>
      )}
      <ErrorNote error={send.error} />
    </div>
  );
}

function Said({ author, what, at, body }: { author: string; what?: string; at: string; body: string }) {
  return (
    <article className="flex flex-col gap-1">
      <header className="flex flex-wrap gap-x-2 text-[12px] text-faint">
        <span className="font-medium text-ink">{author}</span>
        {what && <span>{what}</span>}
        {at && <span>{since(at)}</span>}
      </header>
      {body.trim() && <Prose text={body} />}
    </article>
  );
}

/** Other people's Markdown, shown as the text it is: nothing in it is rendered or loaded. */
function Prose({ text }: { text: string }) {
  return (
    <p className="selectable max-w-[72ch] text-[13.5px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
      {text.replace(/<!--[\s\S]*?-->/g, "").trim()}
    </p>
  );
}
