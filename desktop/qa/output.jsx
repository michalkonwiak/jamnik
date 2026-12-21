import { createRoot } from "react-dom/client";
import { DiffView } from "../src/app/DiffView";
import { OutputText } from "../src/ui/Output";
import "../src/styles.css";

const lines = Array.from(
  { length: 10_000 },
  (_, i) => `${i} ${i % 37 === 0 ? "x".repeat(240) : "test"}`,
).join("\n");
const diff = "diff --git a/fixture b/fixture\n@@ -1,1 +1,10000 @@\n+" + lines.replaceAll("\n", "\n+");
const root = createRoot(document.querySelector("#root"));

window.renderOutput = (suffix = "") =>
  root.render(
    <>
      <OutputText label="Stream" prose text={lines + suffix} />
      <DiffView text={diff} truncated={false} />
      <details>
        <summary>Check</summary>
        <OutputText label="Check output" text={lines} />
      </details>
    </>,
  );

window.renderOutput();
