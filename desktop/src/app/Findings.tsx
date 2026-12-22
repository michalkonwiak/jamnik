import type { DoctorFinding } from "../core/protocol";
import { Button, ErrorNote, Fold, Inching, Inline, Mark } from "../ui/kit";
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
      {doctor.isPending && <Inching label="Checking this repository…" />}
      <ErrorNote error={doctor.error} />
      {doctor.isError && <Button onClick={() => void doctor.refetch()}>Check again</Button>}
      {doctor.data && (
        <>
          <ul className="flex flex-col gap-3 empty:hidden">
            {doctor.data
              .filter((f) => f.level !== "ok")
              .map((f) => (
                <Finding key={f.name} finding={f} />
              ))}
          </ul>
          {passed.length > 0 && (
            <Fold title="Passed checks" count={passed.length}>
              <ul className="flex flex-col gap-3">
                {passed.map((f) => (
                  <Finding key={f.name} finding={f} />
                ))}
              </ul>
            </Fold>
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
      <Mark tone={tone} className="mt-[4px]" />
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[12.5px] font-medium">{f.name}</span>
        <span className="selectable text-[12px] leading-snug break-words text-faint">
          <Inline text={f.detail} />
        </span>
        {f.fix && f.level !== "ok" && (
          <code className="selectable mt-1 bg-ink/6 px-2 py-1 font-mono text-[10.5px] break-words text-muted">
            {f.fix}
          </code>
        )}
      </div>
    </li>
  );
}
