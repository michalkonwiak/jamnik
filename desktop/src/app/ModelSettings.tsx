import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import { blocked } from "../core/models";
import type { Caps, Choice, ModelSettings as Saved, Project, Resolved } from "../core/protocol";
import { Button, ErrorNote, Inching, Inline, Mark, Quiet, Segmented } from "../ui/kit";
import { keys, useModelSettings, useProviders } from "./core";
import { Amount, LEAST_CONTEXT } from "./Limits";
import { ModelPicker } from "./ModelPicker";

type Role = Exclude<keyof Saved, "caps">;

const ROLES: { role: Role; title: string; note: string }[] = [
  { role: "implement", title: "Implementation", note: "Writes the change and any fixes." },
  {
    role: "review",
    title: "Review",
    note: "Reads the diff at the deep level. Follows Implementation unless you set it.",
  },
  {
    role: "compile",
    title: "Planning",
    note: "Turns a request into a plan. Offline costs nothing and is the measured default.",
  },
];
const CAPS: { key: keyof Caps; label: string }[] = [
  { key: "max_tokens", label: "Tokens processed" },
  { key: "max_context", label: "Conversation, tokens" },
  { key: "max_usd", label: "Cost, dollars" },
];
const SOURCE = { task: "this task", project: "this project", global: "everywhere", default: "built-in default" };

/** Save one role's choice in one scope; the rest of that scope stays as it was. */
export function useSaveChoice(repo: string | null) {
  const client = useQueryClient();
  const settings = useModelSettings(repo);
  return useMutation({
    mutationFn: ({ role, choice, project }: { role: Role; choice: Choice | null; project: boolean }) => {
      const scope = project ? settings.data!.project : settings.data!.everywhere;
      return call("settings.set", { repo: project ? repo : null, settings: { ...scope, [role]: choice } });
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.settings }),
  });
}

/** The most any run may use, in one scope. A limit chosen for one run goes past it. */
function useSaveCaps(repo: string | null) {
  const client = useQueryClient();
  const settings = useModelSettings(repo);
  return useMutation({
    mutationFn: ({ caps, project }: { caps: Caps; project: boolean }) => {
      const scope = project ? settings.data!.project : settings.data!.everywhere;
      return call("settings.set", { repo: project ? repo : null, settings: { ...scope, caps } });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.settings });
      // Proposals stay under these.
      void client.invalidateQueries({ queryKey: keys.usage });
    },
  });
}

const NO_CAPS: Caps = { max_tokens: null, max_usd: null, max_context: null };

export function ModelSettings({ project }: { project: Project | null }) {
  const [scope, setScope] = useState<"everywhere" | "project">("everywhere");
  const root = project?.root ?? null;
  const settings = useModelSettings(root);
  const providers = useProviders();
  const save = useSaveChoice(root);
  const saveCaps = useSaveCaps(root);
  const data = settings.data;
  const saved = scope === "project" ? data?.project : data?.everywhere;

  return (
    <>
      <div className="mb-6">
        <Segmented
          label="Applies to"
          value={scope}
          onChange={setScope}
          options={[
            { value: "everywhere", label: "All projects" },
            {
              value: "project",
              label: project ? `Only ${project.name}` : "This project",
              disabled: !project,
            },
          ]}
        />
      </div>
      <ErrorNote error={settings.error ?? save.error ?? saveCaps.error} />
      {data &&
        ROLES.map(({ role, title, note }) => {
          const applies: Resolved = data[role];
          const own = saved?.[role] ?? null;
          return (
            <div key={role} className="mb-6">
              <div className="mb-1.5 flex items-baseline justify-between gap-3">
                <h4 className="text-[13.5px] font-semibold">{title}</h4>
                {own ? (
                  <Quiet onClick={() => save.mutate({ role, choice: null, project: scope === "project" })}>Reset</Quiet>
                ) : (
                  <span className="text-[12px] text-faint">from {SOURCE[applies.scope]}</span>
                )}
              </div>
              <ModelPicker
                label={title}
                value={own ?? applies.choice}
                providers={providers.data}
                loading={providers.isFetching}
                offline={role === "compile"}
                onChange={(choice) => save.mutate({ role, choice, project: scope === "project" })}
              />
              <p>{note}</p>
            </div>
          );
        })}

      {data && (
        <div key={scope} className="setting-row">
          <h3>Limits for every run</h3>
          <p className="mb-3">
            JAMNIK proposes a budget for each run and stays under these. They are not your plan's limits.
          </p>
          <div className="grid gap-4 sm:grid-cols-3">
            {CAPS.map((c) => (
              <Amount
                key={c.key}
                label={c.label}
                cost={c.key === "max_usd"}
                least={c.key === "max_context" ? LEAST_CONTEXT : undefined}
                value={saved?.caps?.[c.key] ?? null}
                placeholder="No limit"
                onChange={(v) =>
                  saveCaps.mutate({ caps: { ...(saved?.caps ?? NO_CAPS), [c.key]: v }, project: scope === "project" })
                }
              />
            ))}
          </div>
          <p className="mt-3">Codex reports no cost, so it does not start while a cost limit is set.</p>
        </div>
      )}

      <div className="setting-row">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="!mb-0">Installed agents</h3>
          <Button onClick={() => void providers.refetch()} disabled={providers.isFetching}>
            {providers.isFetching ? "Checking…" : "Check again"}
          </Button>
        </div>
        {!providers.data && providers.isFetching && <Inching label="Asking the installed CLIs…" />}
        <ErrorNote error={providers.error} />
        {providers.data?.map((p) => {
          const problem = blocked(p);
          return (
            <div key={p.name} className="py-3">
              <div className="flex items-center gap-2 text-[13px] font-medium">
                <Mark tone={problem ? "inconclusive" : p.signed_in ? "confirmed" : "neutral"} />
                {p.label}
                <span className="ml-auto text-[12px] font-normal text-faint">
                  {!p.installed
                    ? "Not installed"
                    : p.signed_in
                      ? `Signed in${p.sign_in ? ` with ${p.sign_in}` : ""}`
                      : p.signed_in === false
                        ? "Signed out"
                        : "Sign-in unknown"}
                </span>
              </div>
              <p className="selectable">
                {problem ? <Inline text={problem} /> : p.version}
                {p.missing.length > 0 && ` This version lacks ${p.missing.join(", ")}.`}
              </p>
              {p.installed && (
                <details className="mt-1 text-[12px] text-faint">
                  <summary className="link w-fit">What it reports</summary>
                  <p className="selectable">
                    {p.models.length} models, from <Inline text={p.source} />.
                  </p>
                  {p.notes.map((n) => (
                    <p key={n} className="selectable">
                      {n}
                    </p>
                  ))}
                </details>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}
