import { Button, Dog } from "../ui/kit";
import { useWidth } from "../ui/Dog";
import { Modal } from "../ui/Modal";

const steps = [
  [
    "Describe one change",
    "Write the outcome and anything to leave alone. Compile builds a plan from your request and the repository. Read it and answer any open questions.",
  ],
  [
    "Choose what can run",
    "Review the project commands before granting trust. Start run lets your agent edit a separate copy of the code. Your agent account limits apply.",
  ],
  [
    "Decide what to keep",
    "Compare the checks and review Changes. Take changes applies the edits to your checkout without committing. Drop run discards the separate copy.",
  ],
] as const;

export function Guide({ onClose, onOpen }: { onClose: () => void; onOpen?: () => void }) {
  const [track, width] = useWidth<HTMLDivElement>();
  return (
    <Modal title="How JAMNIK works" className="guide" onClose={onClose}>
      <div className="overflow-auto px-6 pt-3 pb-6">
        <div ref={track} className="border-b border-line-strong">
          <Dog height={52} at={0} reach={width} className="translate-y-px" />
        </div>
        <ol className="cascade mt-5 grid gap-x-7 gap-y-5 sm:grid-cols-3">
          {steps.map(([title, body]) => (
            <li key={title}>
              <h3 className="mb-1.5 text-[14px] font-semibold">{title}</h3>
              <p className="text-[13px] leading-relaxed text-muted">{body}</p>
            </li>
          ))}
        </ol>
        <Button
          className="mt-7"
          variant="primary"
          size="lg"
          onClick={() => {
            onClose();
            onOpen?.();
          }}
        >
          {onOpen ? "Open repository" : "Back to work"}
        </Button>
      </div>
    </Modal>
  );
}
