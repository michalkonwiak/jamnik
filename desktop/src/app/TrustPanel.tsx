import { useState } from "react";
import { ShieldCheck } from "lucide-react";
// Workspace trust: what JAMNIK would execute in this repository, and the user's decision.
// Core enforces trust; this panel only shows Core's inventory and asks.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { call } from "../core/client";
import type { Surface, SurfaceKind, Trust } from "../core/protocol";
import { Button, Clause, Empty, ErrorNote, Mono } from "../ui/kit";
import { keys } from "./core";

const KIND: Record<SurfaceKind, string> = {
  check: "Check command",
  claude_hook: "Claude Code hook",
  claude_permissions: "Claude Code permissions",
  mcp_server: "MCP server",
  claude_files: "Claude Code project files",
  codex_config: "Codex project config",
  instructions: "Agent instructions",
};

export function useTrust(root: string) {
  return useQuery({
    queryKey: keys.trust(root),
    queryFn: () => call("trust.show", { repo: root }),
  });
}

function useTrustAction(root: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (action: "grant" | "revoke") =>
      call(action === "grant" ? "trust.grant" : "trust.revoke", { repo: root }),
    onSuccess: (trust: Trust) => {
      client.setQueryData(keys.trust(root), trust);
      void client.invalidateQueries({ queryKey: keys.projects });
    },
  });
}

/** The review card shown while a repository is untrusted or changed, before anything runs. */
export function TrustReview({ root, expanded = true }: { root: string; expanded?: boolean }) {
  const [disclosed, setDisclosed] = useState(false);
  const trust = useTrust(root);
  const act = useTrustAction(root);
  const t = trust.data;
  if (!t || t.level === "trusted") return null;
  if (!disclosed && !expanded && t.level !== "changed")
    return (
      <button
        className="flex items-center gap-2 border-y border-line py-3 text-left text-xs font-medium text-muted hover:text-ink"
        onClick={() => setDisclosed(true)}
      >
        <ShieldCheck size={16} />
        Review repository permissions
      </button>
    );
  const runs = t.surfaces.filter((s) => s.runs);
  const idle = t.surfaces.filter((s) => !s.runs);
  return (
    <section
      aria-labelledby="trust-title"
      className="rise flex flex-col gap-3 border-y border-running/40 py-4"
    >
      <div className="flex flex-col gap-1.5">
        <h2 id="trust-title" className="text-[13.5px] font-medium">
          {t.level === "changed"
            ? "This repository changed since you trusted it"
            : "Review repository permissions"}
        </h2>
        <p className="text-[12px] leading-relaxed text-muted">
          Agents and checks can run code with your permissions. Trust this project only if you recognize the
          commands and files below.
        </p>
      </div>
      {t.changes.length > 0 && (
        <ul className="flex flex-col gap-1 text-[12px] text-running">
          {t.changes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
      <Surfaces title="Runs with your permissions" items={runs} />
      <Surfaces title="Present, not loaded by JAMNIK runs" items={idle} />
      {!t.owned && (
        <p className="text-[12px] text-refuted">
          This folder belongs to another user. JAMNIK trusts only your own repositories.
        </p>
      )}
      <div className="flex flex-col items-start gap-2">
        <Button variant="primary" disabled={!t.owned || act.isPending} onClick={() => act.mutate("grant")}>
          {act.isPending ? "Trusting…" : t.level === "changed" ? "Trust again" : "Trust repository"}
        </Button>
        <span className="text-[11.5px] text-faint">Trust applies to the listed configuration.</span>
      </div>
      <ErrorNote error={act.error ?? trust.error} />
    </section>
  );
}

function Surfaces({ title, items }: { title: string; items: Surface[] }) {
  if (items.length === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      <span className="eyebrow">{title}</span>
      <ul className="flex flex-col gap-1.5">
        {items.map((s, i) => (
          <li key={`${s.kind}:${s.source}:${s.detail}`} className="flex flex-col gap-0.5">
            {(items[i - 1]?.kind !== s.kind || items[i - 1]?.source !== s.source) && (
              <span className="text-[11.5px] text-faint">
                {KIND[s.kind]} · <span className="font-mono text-[10.5px]">{s.source}</span>
              </span>
            )}
            <Mono className="selectable break-words text-muted">{s.detail}</Mono>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Everything that can run or steer an agent here, with the decision to allow it. */
export function Permissions({ root }: { root: string }) {
  const trust = useTrust(root);
  const act = useTrustAction(root);
  const t = trust.data;
  if (!t) return trust.error ? <ErrorNote error={trust.error} /> : <Empty>Reading permissions…</Empty>;
  if (t.level !== "trusted") return <TrustReview root={root} />;
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-[56ch] text-[13px] leading-relaxed text-muted">
          You trust this repository
          {t.granted_at !== null && ` since ${new Date(t.granted_at * 1000).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" })}`}
          . JAMNIK may run what is listed here and start agents. Any change to it asks you again.
        </p>
        <Button disabled={act.isPending} onClick={() => act.mutate("revoke")}>
          Revoke trust
        </Button>
      </div>
      <ErrorNote error={act.error} />
      <Surfaces title="Runs with your permissions" items={t.surfaces.filter((s) => s.runs)} />
      <Surfaces title="Present, not loaded by JAMNIK runs" items={t.surfaces.filter((s) => !s.runs)} />
    </>
  );
}

/** A quiet line once trusted, with the way back. */
export function TrustStatus({ root }: { root: string }) {
  const trust = useTrust(root);
  const act = useTrustAction(root);
  const t = trust.data;
  if (!t || t.level !== "trusted") return null;
  const checks = t.surfaces.filter((s) => s.kind === "check").length;
  return (
    <Clause title="Workspace trust" aside="trusted">
      <p className="text-[11.5px] leading-relaxed text-faint">
        JAMNIK may run {checks} check command{checks === 1 ? "" : "s"} and start agents here. A new check
        command or changed agent configuration asks again.
      </p>
      <div>
        <Button variant="ghost" onClick={() => act.mutate("revoke")} disabled={act.isPending}>
          Revoke trust
        </Button>
      </div>
      <ErrorNote error={act.error} />
    </Clause>
  );
}
