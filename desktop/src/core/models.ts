// How a model choice reads in the UI. A model JAMNIK asked for and a model the CLI reported are
// different facts, and the labels keep them apart.
import type { Choice, ModelInfo, Provider, RunView } from "./protocol";

export const PROVIDER_LABEL: Record<string, string> = { claude: "Claude Code", codex: "Codex" };

export function findModel(providers: Provider[] | undefined, choice: Choice): ModelInfo | undefined {
  return providers?.find((p) => p.name === choice.provider)?.models.find((m) => m.id === choice.model);
}

/** "Codex · GPT-6.2-Sol · high"; without a model or effort, the CLI decides. */
export function choiceLabel(choice: Choice, providers?: Provider[]): string {
  if (choice.provider === "offline") return "Offline, no model";
  const model = choice.model
    ? (findModel(providers, choice)?.name ?? choice.model)
    : "default model";
  return [PROVIDER_LABEL[choice.provider], model, choice.effort].filter(Boolean).join(" · ");
}

/** The efforts a choice may use: the model's own, or the provider's for a model it does not list. */
export function effortsFor(provider: Provider | undefined, model: string | null) {
  if (!provider) return [];
  const known = provider.models.find((m) => (model ? m.id === model : m.is_default));
  return known ? known.efforts : provider.efforts;
}

/** A model name the CLI accepts as an argument. Core checks it again. */
export const validModel = (name: string) => /^[A-Za-z0-9][A-Za-z0-9._:/@[\]-]{0,119}$/.test(name);

/** What a run worked on. `confirmed` only when the CLI itself named the model. */
export function runModel(run: Pick<RunView, "agent" | "model" | "effort" | "models">) {
  const confirmed = run.models.length > 0;
  return {
    name: confirmed ? run.models.join(", ") : (run.model ?? "default model"),
    confirmed,
    provider: PROVIDER_LABEL[run.agent] ?? run.agent,
    effort: run.effort,
  };
}

/** Whether a choice can run now, and what to do when it cannot. */
export function blocked(provider: Provider | undefined): string | null {
  if (!provider) return null;
  if (!provider.installed) return `${provider.label} is not installed.`;
  if (provider.signed_in === false)
    return `${provider.label} is signed out. Run \`${provider.login_command}\` in a terminal.`;
  return null;
}
