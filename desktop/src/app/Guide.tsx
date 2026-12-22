import { FileCheck2, GitBranch, GitPullRequestArrow } from "lucide-react";
import { motion } from "motion/react";
import { Button, Sygnet } from "../ui/kit";
import { Modal } from "../ui/Modal";
import { useMotionPreference } from "./preferences";

const steps = [
  [
    FileCheck2,
    "Describe one change",
    "Write the outcome and anything to leave alone. Compile builds a local plan from your request and the repository. Read it and answer any open questions.",
  ],
  [
    GitBranch,
    "Choose what can run",
    "Review the project commands before granting trust. Start run lets your agent edit a separate copy of the code. Your agent account limits apply.",
  ],
  [
    GitPullRequestArrow,
    "Decide what to keep",
    "Compare the checks and review Changes. Take changes applies the edits to your checkout without committing. Drop run discards the separate copy.",
  ],
] as const;

export function Guide({ onClose, onOpen }: { onClose: () => void; onOpen?: () => void }) {
  const reduced = useMotionPreference();
  return (
    <Modal title="How JAMNIK works" className="guide" onClose={onClose}>
      <div className="overflow-auto p-6">
        <ol className="flex flex-col gap-6">
          {steps.map(([Icon, title, body], index) => (
            <motion.li
              key={title}
              className="flex gap-4"
              initial={reduced ? false : { opacity: 0, y: 5 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18, delay: reduced ? 0 : index * 0.035 }}
            >
              <Icon className="mt-0.5 shrink-0 text-muted" size={19} />
              <div>
                <h3 className="mb-1 text-[14px] font-semibold">{title}</h3>
                <p className="leading-relaxed text-muted">{body}</p>
              </div>
            </motion.li>
          ))}
        </ol>
      </div>
      <footer className="flex items-center justify-between border-t border-line px-5 py-3">
        <Sygnet />
        <Button
          variant="primary"
          onClick={() => {
            onClose();
            onOpen?.();
          }}
        >
          {onOpen ? "Open repository" : "Back to work"}
        </Button>
      </footer>
    </Modal>
  );
}
