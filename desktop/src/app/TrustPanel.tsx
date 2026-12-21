// Workspace trust: what JAMNIK would execute in this repository, and the user's decision.
// Core enforces trust; this panel only shows Core's inventory and asks.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { call } from "../core/client";
import type { Surface, SurfaceKind, Trust } from "../core/protocol";
import { Button, Clause, ErrorNote, Mono } from "../ui/kit";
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
export function TrustReview({ root }: { root: string }) {
  const trust = useTrust(root);
  const act = useTrustAction(root);
  const t = trust.data;
  if (!t || t.level === "trusted") return null;
  const runs = t.surfaces.filter((s) => s.runs);
  const idle = t.surfaces.filter((s) => !s.runs);
  return (
    <section
      aria-labelledby="trust-title"
      className="rise flex flex-col gap-4 rounded-[12px] border border-running/40 bg-running/[0.06] p-4"
    >
      <div className="flex flex-col gap-1.5">
        <h2 id="trust-title" className="text-[13.5px] font-medium">
          {t.level === "changed" ? "This repository changed since you trusted it" : "Trust this repository to run it"}
        </h2>
        <p className="text-[12px] leading-relaxed text-muted">
          Compiling a spec runs nothing. Verifying and running an agent execute what this
          repository defines, with your permissions. JAMNIK runs nothing here until you trust it.
        </p>
      </div>
      {t.changes.length > 0 && (
        <ul className="flex flex-col gap-1 text-[12px] text-running">
          {t.changes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
      <Surfaces title="Runs during checks and agent runs" items={runs} />
      <Surfaces title="Present, not loaded by JAMNIK runs" items={idle} />
      {!t.owned && (
        <p className="text-[12px] text-refuted">
          This folder belongs to another user. JAMNIK trusts only your own repositories.
        </p>
      )}
      <div className="flex items-center gap-3">
        <Button variant="primary" disabled={!t.owned || act.isPending} onClick={() => act.mutate("grant")}>
          {act.isPending ? "Trusting…" : t.level === "changed" ? "Trust again" : "Trust repository"}
        </Button>
        <span className="text-[11.5px] text-faint">Trust covers what is listed here, as it is now.</span>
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
        {items.map((s) => (
          <li key={`${s.kind}:${s.source}:${s.detail}`} className="flex flex-col gap-0.5">
            <span className="text-[11.5px] text-faint">
              {KIND[s.kind]} · <span className="font-mono text-[10.5px]">{s.source}</span>
            </span>
            <Mono className="selectable break-words text-muted">{s.detail}</Mono>
          </li>
        ))}
      </ul>
    </div>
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
        JAMNIK may run {checks} check command{checks === 1 ? "" : "s"} and start agents here. A
        new check command or changed agent configuration asks again.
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
