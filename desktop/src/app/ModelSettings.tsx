import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import { blocked } from "../core/models";
import type { Choice, ModelSettings as Saved, Project, Resolved } from "../core/protocol";
import { Button, Dot, Empty, ErrorNote, Inline, Segmented } from "../ui/kit";
import { keys, useModelSettings, useProviders } from "./core";
import { ModelPicker } from "./ModelPicker";

type Role = keyof Saved;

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

export function ModelSettings({ project }: { project: Project | null }) {
  const [scope, setScope] = useState<"everywhere" | "project">("everywhere");
  const root = project?.root ?? null;
  const settings = useModelSettings(root);
  const providers = useProviders();
  const save = useSaveChoice(root);
  const data = settings.data;
  const saved = scope === "project" ? data?.project : data?.everywhere;

  return (
    <>
      <div className="mb-5">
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
      <ErrorNote error={settings.error ?? save.error} />
      {data &&
        ROLES.map(({ role, title, note }) => {
          const applies: Resolved = data[role];
          const own = saved?.[role] ?? null;
          return (
            <div key={role} className="mb-5">
              <div className="mb-1.5 flex items-baseline justify-between gap-3">
                <h4 className="text-[13px] font-medium">{title}</h4>
                {own ? (
                  <button
                    type="button"
                    className="text-[11.5px] text-faint hover:text-ink"
                    onClick={() => save.mutate({ role, choice: null, project: scope === "project" })}
                  >
                    Reset
                  </button>
                ) : (
                  <span className="text-[11.5px] text-faint">from {SOURCE[applies.scope]}</span>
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

      <div className="setting-row">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="!mb-0">Installed agents</h3>
          <Button onClick={() => void providers.refetch()} disabled={providers.isFetching}>
            {providers.isFetching ? "Checking…" : "Check again"}
          </Button>
        </div>
        {!providers.data && providers.isFetching && <Empty>Asking the installed CLIs…</Empty>}
        <ErrorNote error={providers.error} />
        {providers.data?.map((p) => {
          const problem = blocked(p);
          return (
            <div key={p.name} className="border-t border-line py-3 first-of-type:border-t-0">
              <div className="flex items-center gap-2 text-[13px] font-medium">
                <Dot tone={problem ? "inconclusive" : p.signed_in ? "confirmed" : "neutral"} />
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
                  <summary className="cursor-default hover:text-ink">What it reports</summary>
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
