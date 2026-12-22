import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { Button } from "./kit";

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [result, setResult] = useState<"copied" | "failed" | null>(null);
  const timeout = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timeout.current), []);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setResult("copied");
    } catch {
      setResult("failed");
    }
    window.clearTimeout(timeout.current);
    timeout.current = window.setTimeout(() => setResult(null), 2500);
  }
  return (
    <Button variant="ghost" onClick={() => void copy()} aria-label={label}>
      {result === "copied" ? <Check size={14} /> : <Copy size={14} />}
      <span aria-live="polite">
        {result === "copied" ? "Copied" : result === "failed" ? "Copy unavailable" : label}
      </span>
    </Button>
  );
}
