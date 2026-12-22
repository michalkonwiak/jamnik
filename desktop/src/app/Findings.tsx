import type { DoctorFinding } from "../core/protocol";
import { Button, Dot, Empty, ErrorNote, Inline } from "../ui/kit";
import type { useDoctor } from "./core";

export function findingsSummary(findings: DoctorFinding[]): string {
  const bad = findings.filter((f) => f.level !== "ok").length;
  return bad === 0 ? "all clear" : `${bad} to look at`;
}

/** What `doctor` found in the repository: what needs attention, then the passed checks. */
export function Findings({ doctor }: { doctor: ReturnType<typeof useDoctor> }) {
  const passed = doctor.data?.filter((f) => f.level === "ok") ?? [];
  return (
    <>
      {doctor.isPending && <Empty>Checking this repository…</Empty>}
      <ErrorNote error={doctor.error} />
      {doctor.isError && <Button onClick={() => void doctor.refetch()}>Check again</Button>}
      {doctor.data && (
        <>
          <ul className="flex flex-col gap-3">
            {doctor.data
              .filter((f) => f.level !== "ok")
              .map((f) => (
                <Finding key={f.name} finding={f} />
              ))}
          </ul>
          {passed.length > 0 && (
            <details>
              <summary className="cursor-pointer text-xs font-medium text-muted">
                Passed checks ({passed.length})
              </summary>
              <ul className="mt-3 flex flex-col gap-3">
                {passed.map((f) => (
                  <Finding key={f.name} finding={f} />
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </>
  );
}

function Finding({ finding: f }: { finding: DoctorFinding }) {
  const tone = f.level === "ok" ? "confirmed" : f.level === "warn" ? "inconclusive" : "refuted";
  return (
    <li className="flex gap-2.5">
      <span className="pt-[6px]">
        <Dot tone={tone} />
      </span>
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[12.5px] font-medium">{f.name}</span>
        <span className="selectable text-[11.5px] leading-snug break-words text-faint">
          <Inline text={f.detail} />
        </span>
        {f.fix && f.level !== "ok" && (
          <code className="selectable mt-1 rounded-[5px] bg-sunken px-1.5 py-1 font-mono text-[10.5px] break-words text-muted">
            {f.fix}
          </code>
        )}
      </div>
    </li>
  );
}
