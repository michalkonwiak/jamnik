import { CopyButton } from "../ui/CopyButton";
import type { UseQueryResult } from "@tanstack/react-query";
import { type CoreStatus, inDesktop, restartCore } from "../core/client";
import { type Initialized, PROTOCOL } from "../core/protocol";
import { Button, ErrorNote, Sygnet, Mono } from "../ui/kit";

const INSTALL = "uv tool install git+https://github.com/michalkonwiak/jamnik";

/** Shown until Core runs and speaks this app's protocol. */
export function CoreGate({ status, init }: { status: CoreStatus | null; init: UseQueryResult<Initialized> }) {
  return (
    <div className="flex flex-1 overflow-y-auto p-8">
      <div className="rise m-auto flex w-full max-w-md flex-col gap-4">
        <div className="eyebrow flex items-center gap-3">
          <Sygnet className="w-14" /> JAMNIK Core
        </div>
        <h1 className="display text-[40px]">{title(status, init)}</h1>
        {body(status, init)}
      </div>
    </div>
  );
}

function title(status: CoreStatus | null, init: UseQueryResult<Initialized>): string {
  if (!inDesktop) return "Open JAMNIK as a desktop app";
  if (status?.state === "missing") return "Install JAMNIK Core";
  if (status?.state === "outdated") return "Update JAMNIK Core";
  if (status?.state === "stopped") return "JAMNIK Core stopped";
  if (init.isError) return "JAMNIK Core did not answer";
  if (init.data) return "Update JAMNIK Core";
  return "Starting JAMNIK Core…";
}

function body(status: CoreStatus | null, init: UseQueryResult<Initialized>) {
  if (!inDesktop)
    return (
      <p className="text-muted">
        This page talks to JAMNIK Core through the desktop shell. Run <Mono>pnpm tauri dev</Mono> instead of
        opening it in a browser.
      </p>
    );
  if (status?.state === "missing")
    return (
      <>
        <p className="text-muted">
          The app runs the <Mono>jamnik</Mono> command on this Mac and could not find it. Install it, then
          retry.
        </p>
        <pre className="selectable rounded-[8px] border border-line bg-sunken px-3 py-2 font-mono text-[12px] break-all whitespace-pre-wrap">
          {INSTALL}
        </pre>
        <div>
          <CopyButton label="Copy install command" text={INSTALL} />
        </div>
        <details className="text-[12px] text-faint">
          <summary className="cursor-default">Looked in</summary>
          <ul className="mt-1 list-inside list-disc">
            {status.tried.map((t) => (
              <li key={t} className="selectable font-mono">
                {t}
              </li>
            ))}
          </ul>
        </details>
        <Retry />
      </>
    );
  if (status?.state === "outdated")
    return (
      <>
        <p className="text-muted">
          <Mono>{status.command}</Mono> is older than this app: it has no <Mono>serve</Mono> command. Update
          it, then retry.
        </p>
        <pre className="selectable rounded-[8px] border border-line bg-sunken px-3 py-2 font-mono text-[12px] break-all whitespace-pre-wrap">
          {INSTALL} --force
        </pre>
        <div>
          <CopyButton label="Copy update command" text={INSTALL + " --force"} />
        </div>
        <Retry />
      </>
    );
  if (status?.state === "stopped")
    return (
      <>
        <p className="text-muted">
          <Mono>{status.command} serve</Mono> exited: {status.reason}. Runs in progress keep going in their
          own processes.
        </p>
        <Retry />
      </>
    );
  if (init.isError)
    return (
      <>
        <ErrorNote error={init.error} />
        <p className="text-muted">
          This app speaks protocol {PROTOCOL}. An older <Mono>jamnik</Mono> without <Mono>jamnik serve</Mono>{" "}
          cannot answer; update it with <Mono>{INSTALL} --force</Mono>.
        </p>
        <Retry />
      </>
    );
  if (init.data)
    return (
      <>
        <p className="text-muted">
          JAMNIK Core {init.data.core_version} speaks protocol {init.data.protocol}; this app needs {PROTOCOL}
          .
        </p>
        <pre className="selectable rounded-[8px] border border-line bg-sunken px-3 py-2 font-mono text-[12px] break-all whitespace-pre-wrap">
          {INSTALL} --force
        </pre>
        <div>
          <CopyButton label="Copy update command" text={INSTALL + " --force"} />
        </div>
        <Retry />
      </>
    );
  return <p className="text-muted">Looking for the jamnik command…</p>;
}

function Retry() {
  return (
    <div>
      <Button variant="primary" onClick={() => void restartCore()}>
        Retry
      </Button>
    </div>
  );
}
