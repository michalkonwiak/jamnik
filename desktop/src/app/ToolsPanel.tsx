import { useQuery } from "@tanstack/react-query";
import { useContext } from "react";
import { call } from "../core/client";
import { counted } from "../core/git";
import { tildify } from "../core/paths";
import type { Project, Skill } from "../core/protocol";
import { Callout, Clause, Empty, ErrorNote, Inching, Quiet, Switch } from "../ui/kit";
import { useProviders } from "./core";
import { PreferencesContext, UpdatePreferences } from "./preferences";

/** What the agent CLIs bring along by themselves: skills, instruction files, MCP servers. */
export function Tools({ project }: { project: Project }) {
  const found = useQuery({
    queryKey: ["extensions", project.root],
    queryFn: () => call("extensions.list", { repo: project.root }),
  });
  const providers = useProviders().data ?? [];
  const { ownTools } = useContext(PreferencesContext);
  const update = useContext(UpdatePreferences);
  const own = ownTools.includes(project.root);
  const names = (agents: string[]) =>
    agents.map((a) => providers.find((p) => p.name === a)?.label ?? a).join(", ");
  const set = (on: boolean) =>
    update({ ownTools: on ? [...ownTools, project.root] : ownTools.filter((root) => root !== project.root) });

  if (!found.data) return found.error ? <ErrorNote error={found.error} /> : <Inching label="Asking the agents…" />;
  const { skills, instructions, mcp } = found.data;
  const files = Object.entries(instructions);
  return (
    <>
      <Clause
        title="Skills"
        aside={
          <Quiet disabled={found.isFetching} onClick={() => void found.refetch()}>
            Look again
          </Quiet>
        }
      >
        <Empty>
          Type $ in a message to use one. An agent also picks one by its description. JAMNIK starts Claude Code
          without skills unless you turn on your own tools below.
        </Empty>
        <Skills title="In this project" skills={skills.filter((s) => s.scope === "project")} names={names} />
        <Skills title="Yours, in every project" skills={skills.filter((s) => s.scope === "user")} names={names} />
      </Clause>
      <Clause title="Project instructions">
        {files.length === 0 ? (
          <Empty>No AGENTS.md or CLAUDE.md in this project. The agent CLIs read them before every task.</Empty>
        ) : (
          <ul className="flex flex-col gap-1.5 text-[13px]">
            {files.map(([file, agents]) => (
              <li key={file} className="flex items-baseline gap-3">
                <span className="font-mono text-[12px]">{file}</span>
                <span className="text-[12.5px] text-faint">read by {names(agents)}</span>
              </li>
            ))}
          </ul>
        )}
      </Clause>
      <Clause title="Your own tools">
        <Empty>
          {mcp === null
            ? "Codex could not list its MCP servers."
            : mcp.length === 0
              ? "Codex has no MCP servers set up."
              : `Codex has ${counted(mcp.length, "MCP server")}: ${mcp.map((s) => (s.enabled ? s.name : `${s.name} (off)`)).join(", ")}.`}{" "}
          Runs leave out your MCP servers and your CLI settings unless you allow them here.
        </Empty>
        <Switch checked={own} onChange={set} label="Give agents my MCP servers and CLI settings in this project" />
        <Callout tone={own ? "refuted" : "neutral"} title={own ? "New runs here use your own tools" : "What this gives up"}>
          MCP servers run outside any sandbox. {providers.find((p) => p.name === "codex")?.reach_with_own.says}
        </Callout>
      </Clause>
    </>
  );
}

function Skills({ title, skills, names }: { title: string; skills: Skill[]; names: (agents: string[]) => string }) {
  if (skills.length === 0) return null;
  return (
    <div className="flex flex-col gap-2 pt-2">
      <h4 className="text-[12.5px] font-medium text-muted">{title}</h4>
      <ul className="flex flex-col gap-3">
        {skills.map((s) => (
          <li key={s.path} className="flex flex-col gap-0.5" title={tildify(s.path)}>
            <span className="flex items-baseline justify-between gap-4">
              <span className="font-mono text-[12.5px]">${s.name}</span>
              <span className="shrink-0 text-[12px] text-faint">{names(s.agents)}</span>
            </span>
            {s.description && <span className="line-clamp-2 max-w-[70ch] text-[12.5px] text-muted">{s.description}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}
