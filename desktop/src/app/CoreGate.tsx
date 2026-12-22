import { CopyButton } from "../ui/CopyButton";
import type { UseQueryResult } from "@tanstack/react-query";
import { type CoreStatus, inDesktop, restartCore } from "../core/client";
import { type Initialized, PROTOCOL } from "../core/protocol";
import { Button, Dog, ErrorNote, Mono } from "../ui/kit";

const INSTALL = "uv tool install git+https://github.com/michalkonwiak/jamnik";

/** Shown until Core runs and speaks this app's protocol. */
export function CoreGate({ status, init }: { status: CoreStatus | null; init: UseQueryResult<Initialized> }) {
  const starting = inDesktop && !init.isError && !init.data && (!status || ["starting", "ready"].includes(status.state));
  return (
    <div className="flex flex-1 flex-col overflow-y-auto px-[7%] py-10">
      <div className="rise my-auto flex w-full max-w-xl flex-col gap-5">
        <Dog height={56} reach={220} at={0} mood={starting ? "sniffing" : "asleep"} />
        <h1 className="display text-[clamp(30px,5vw,54px)]">{title(status, init)}</h1>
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
      <p className="max-w-[56ch] text-[14px] leading-relaxed text-muted">
        This page talks to JAMNIK Core through the desktop shell. Run <Mono>pnpm tauri dev</Mono> instead of
        opening it in a browser.
      </p>
    );
  if (status?.state === "missing")
    return (
      <>
        <p className="max-w-[56ch] text-[14px] leading-relaxed text-muted">
          The app runs the <Mono>jamnik</Mono> command on this Mac and could not find it. Install it, then
          retry.
        </p>
        <pre className="selectable bg-ink/6 px-4 py-3 font-mono text-[11.5px] break-all whitespace-pre-wrap">
          {INSTALL}
        </pre>
        <div>
          <CopyButton label="Copy install command" text={INSTALL} />
        </div>
        <details className="text-[12px] text-faint">
          <summary className="link w-fit">Looked in</summary>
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
        <p className="max-w-[56ch] text-[14px] leading-relaxed text-muted">
          <Mono>{status.command}</Mono> is older than this app: it has no <Mono>serve</Mono> command. Update
          it, then retry.
        </p>
        <pre className="selectable bg-ink/6 px-4 py-3 font-mono text-[11.5px] break-all whitespace-pre-wrap">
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
        <p className="max-w-[56ch] text-[14px] leading-relaxed text-muted">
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
        <p className="max-w-[56ch] text-[14px] leading-relaxed text-muted">
          This app speaks protocol {PROTOCOL}. An older <Mono>jamnik</Mono> without <Mono>jamnik serve</Mono>{" "}
          cannot answer; update it with <Mono>{INSTALL} --force</Mono>.
        </p>
        <Retry />
      </>
    );
  if (init.data)
    return (
      <>
        <p className="max-w-[56ch] text-[14px] leading-relaxed text-muted">
          JAMNIK Core {init.data.core_version} speaks protocol {init.data.protocol}; this app needs {PROTOCOL}
          .
        </p>
        <pre className="selectable bg-ink/6 px-4 py-3 font-mono text-[11.5px] break-all whitespace-pre-wrap">
          {INSTALL} --force
        </pre>
        <div>
          <CopyButton label="Copy update command" text={INSTALL + " --force"} />
        </div>
        <Retry />
      </>
    );
  return <p className="max-w-[56ch] text-[14px] leading-relaxed text-muted">Looking for the jamnik command…</p>;
}

function Retry() {
  return (
    <div>
      <Button variant="primary" size="lg" onClick={() => void restartCore()}>
        Retry
      </Button>
    </div>
  );
}
