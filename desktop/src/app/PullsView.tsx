import { ArrowLeft, ExternalLink } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { call } from "../core/client";
import { ago, counted } from "../core/git";
import { choiceLabel } from "../core/models";
import type { ForgeState, Project, Pull, PullEvidence, PullsParams, Review, Thread } from "../core/protocol";
import { checkTask, READY_TONE, standing, threadTask } from "../core/pulls";
import { Button, Callout, Clause, Dot, Empty, ErrorNote, Mono, Segmented, Stamp, Switch } from "../ui/kit";
import { CopyButton } from "../ui/CopyButton";
import { keys, useModelSettings } from "./core";
import { DiffView } from "./DiffView";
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
  return (
    <div className="document rise min-w-0 flex-1 overflow-y-auto" key={String(open)}>
      <div className="mx-auto flex flex-col gap-7 pb-20">
        {state.isPending ? (
          <p role="status" className="text-muted">
            Asking the hosting service…
          </p>
        ) : state.error ? (
          <ErrorNote error={state.error} />
        ) : !state.data.ready ? (
          <Unavailable state={state.data} onRetry={() => void state.refetch()} busy={state.isFetching} />
        ) : open === "new" ? (
          <NewPull project={project} repo={state.data.repo!} onDone={setOpen} onChanges={actions.onChanges} />
        ) : open !== null ? (
          <PullPage project={project} number={open} onBack={() => setOpen(null)} {...actions} />
        ) : (
          <PullList project={project} repo={state.data.repo!} onOpen={setOpen} />
        )}
      </div>
    </div>
  );
}

function Unavailable({ state, onRetry, busy }: { state: ForgeState; onRetry: () => void; busy: boolean }) {
  return (
    <>
      <h1 className="display text-[30px]">Pull requests</h1>
      <div className="flex max-w-lg flex-col items-start gap-3 text-[13px] leading-relaxed text-muted">
        <p className="font-medium text-ink">{state.reason}</p>
        {state.fix && (
          <>
            <p>
              JAMNIK works through the GitHub CLI, which keeps your sign-in. Run this in a terminal, then check
              again.
            </p>
            <div className="flex items-center gap-2">
              <Mono className="selectable rounded-[6px] bg-sunken px-2.5 py-1.5 text-ink">{state.fix}</Mono>
              <CopyButton text={state.fix} label="Copy" />
            </div>
          </>
        )}
        <Button disabled={busy} onClick={onRetry}>
          {busy ? "Checking…" : "Check again"}
        </Button>
      </div>
    </>
  );
}

function PullList({
  project,
  repo,
  onOpen,
}: {
  project: Project;
  repo: string;
  onOpen: (n: number | "new") => void;
}) {
  const [filter, setFilter] = useState<Filter>("open");
  const list = useQuery({
    queryKey: [...keys.pulls(project.root), "list", filter],
    queryFn: () => call("pulls.list", { repo: project.root, state: filter }),
    staleTime: 30_000,
  });
  return (
    <>
      <header className="flex flex-col gap-4">
        <h1 className="display text-[30px]">Pull requests</h1>
        <div className="flex flex-wrap items-center gap-3">
          <Segmented
            label="State"
            value={filter}
            options={[
              { value: "open", label: "Open" },
              { value: "merged", label: "Merged" },
              { value: "closed", label: "Closed" },
            ]}
            onChange={setFilter}
          />
          <span className="text-[12.5px] text-faint">{repo}</span>
          <Button className="ml-auto" disabled={list.isFetching} onClick={() => void list.refetch()}>
            {list.isFetching ? "Loading…" : "Refresh"}
          </Button>
          <Button variant="primary" onClick={() => onOpen("new")}>
            New pull request
          </Button>
        </div>
      </header>
      <ErrorNote error={list.error} />
      {list.isPending && <Empty>Loading pull requests…</Empty>}
      {list.data?.length === 0 && <Empty>No {filter} pull requests.</Empty>}
      <ul className="flex flex-col">
        {list.data?.map((p) => {
          const s = standing(p);
          return (
            <li key={p.number} className="border-t border-line first:border-t-0">
              <button
                type="button"
                onClick={() => onOpen(p.number)}
                className="group flex w-full items-start gap-3 py-3 text-left"
              >
                <span className="pt-[7px]">
                  <Dot tone={s.tone} />
                </span>
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="text-[13.5px] group-hover:underline">{p.title}</span>
                  <span className="flex flex-wrap gap-x-3 text-[12px] text-faint">
                    <span>#{p.number}</span>
                    <span>{p.author}</span>
                    <span>
                      {p.head} → {p.base}
                    </span>
                    <span>{since(p.updated_at)}</span>
                  </span>
                </span>
                <span className="shrink-0 pt-0.5 text-[12px] text-muted">{s.text}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}

const FIELD =
  "min-w-0 rounded-[8px] border border-line-strong bg-raised px-3 text-[13px] focus-visible:outline-offset-0";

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
      <Back onClick={() => onDone(null)} />
      <h1 className="display text-[30px]">New pull request</h1>
      <ErrorNote error={proposal.error} />
      {proposal.isPending && <Empty>Reading the branch…</Empty>}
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
              className={`${FIELD} h-8 w-44 font-mono text-[12px]`}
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
              className={`${FIELD} h-9`}
              value={title}
              maxLength={256}
              onChange={(e) => setEdited({ ...edited, title: e.target.value })}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="text-[12px] text-faint">Description</span>
            <textarea
              className={`${FIELD} resize-y py-2.5 leading-relaxed select-text`}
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
  onBack,
  onTask,
}: { project: Project; number: number; onBack: () => void } & Actions) {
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
    onSuccess: onTask,
  });
  const p = pull.data;
  if (!p)
    return (
      <>
        <Back onClick={onBack} />
        {pull.error ? <ErrorNote error={pull.error} /> : <Empty>Loading pull request #{number}…</Empty>}
      </>
    );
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
      <Back onClick={onBack} />
      <header className="flex flex-col gap-3">
        <h1 className="display selectable text-[clamp(23px,3.6cqw,32px)]">{p.title}</h1>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[12.5px] text-muted">
          <Stamp tone={s.tone}>{s.text}</Stamp>
          <span>
            #{p.number} by {p.author}
          </span>
          <Mono>
            {p.head} → {p.base}
          </Mono>
          <span>
            {counted(p.files, "file")}, <span className="text-confirmed">+{p.additions}</span>{" "}
            <span className="text-refuted">−{p.deletions}</span>
          </span>
          <Button className="ml-auto" disabled={web.isPending} onClick={() => web.mutate()}>
            <ExternalLink size={13} /> {p.ready ? "Merge on GitHub" : "Open on GitHub"}
          </Button>
        </div>
        <ErrorNote error={web.error ?? fix.error} />
      </header>
      {p.readiness.length > 0 && (
        <section aria-label="Merge readiness" className="flex flex-col gap-2">
          <h2 className="text-[13.5px] font-medium">{p.ready ? "Ready to merge" : "Not ready to merge"}</h2>
          <ul className="flex flex-col gap-1.5 text-[12.5px]">
            {p.readiness.map((i) => (
              <li key={i.text} className="flex items-baseline gap-2.5">
                <Dot tone={READY_TONE[i.state]} />
                <span className={i.state === "ok" ? "text-muted" : ""}>{i.text}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="flex">
        <Segmented
          label="Section"
          value={tab}
          options={[
            { value: "conversation", label: "Conversation" },
            { value: "changes", label: "Changes" },
            { value: "checks", label: `CI · ${p.checks.length}` },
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
              className="flex min-h-11 items-center gap-3 border-t border-line py-1.5 text-[13px] first:border-t-0"
            >
              <Dot tone={{ passed: "confirmed", failed: "refuted", pending: "running", skipped: "neutral" }[c.state] as "confirmed"} />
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
  if (!diff.data) return <Empty>Loading the diff…</Empty>;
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
          <li key={i} className="flex items-start gap-4 border-t border-line py-2.5 text-[13px] first:border-t-0">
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
    <section aria-label={`Conversation on ${thread.path}`} className="flex flex-col gap-3 border-t border-line pt-4">
      <header className="flex items-center gap-3">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="min-w-0 truncate text-left font-mono text-[12px] hover:underline"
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
        className={`${FIELD} resize-y py-2 leading-relaxed`}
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
    <p className="selectable text-[13px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
      {text.replace(/<!--[\s\S]*?-->/g, "").trim()}
    </p>
  );
}

function Back({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="-mb-3 flex items-center gap-1.5 self-start text-[12.5px] text-muted hover:text-ink"
    >
      <ArrowLeft size={14} /> Pull requests
    </button>
  );
}
